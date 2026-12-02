"""Room coordinator: wires temperature, windows and TRV settings for one Danfoss Ally TRV."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from ..const import (
    CONF_CHILD_LOCK,
    CONF_RADIATOR_COVERED,
    CONF_SCHEDULE_ENABLED,
    DEFAULT_TIME_SYNC_HOURS,
)
from .models import RoomConfig
from .temperature import TemperatureSync
from .windows import WindowMonitor
from .zha_client import ZhaDanfossClient, ZhaDeviceResolutionError, resolve_ieee_for_entity

_LOGGER = logging.getLogger(__name__)


class AllyRoomManager:
    """Coordinates external sensors, window state, time, settings, and schedule for one room."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ZhaDanfossClient | None = None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client or ZhaDanfossClient(hass)
        self.config = RoomConfig.from_mapping(entry.data, entry.options)

        self.ieee: str | None = None

        self.last_schedule_sync_at: datetime | None = None
        self.last_time_sync_at: datetime | None = None
        self.last_settings_sync_at: datetime | None = None
        self.last_sync_status: str = "pending"
        self.last_error: str | None = None

        # Options snapshot the manager is currently running with. Used to tell
        # "user changed options in the UI" (reload) apart from "we persisted a
        # switch state ourselves" (no reload needed).
        self._applied_options: dict[str, Any] = dict(entry.options)

        # True until a full sync (settings + schedule + temp + windows) has run
        # with a resolved IEEE. Retried from the periodic temperature refresh.
        self._full_sync_pending: bool = True

        self.temperature = TemperatureSync(
            hass,
            room_name=self.config.room_name,
            sensor_entity_id=self.config.external_temp_entity_id,
            min_delta=self.config.temp_min_delta,
            write=self._write_temperature,
            notify=self._notify_listeners,
        )
        self.windows = WindowMonitor(
            hass,
            entity_ids=self.config.window_entity_ids,
            open_delay=self.config.window_open_delay,
            close_delay=self.config.window_close_delay,
            write=self._write_window_state,
            notify=self._notify_listeners,
        )

        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._startup_unsub: CALLBACK_TYPE | None = None

    # --- state exposed to entities -------------------------------------------

    @property
    def external_temp_enabled(self) -> bool:
        """True if an external temperature sensor is configured for this room."""
        return self.temperature.enabled

    @property
    def current_external_temp(self) -> float | None:
        return self.temperature.current_temp

    @property
    def last_temp_sent(self) -> float | None:
        return self.temperature.last_sent

    @property
    def last_temp_sent_at(self) -> datetime | None:
        return self.temperature.last_sent_at

    @property
    def external_temp_is_stale(self) -> bool:
        return self.temperature.is_stale

    @property
    def raw_windows_open(self) -> bool:
        return self.windows.raw_open

    @property
    def effective_window_open(self) -> bool:
        return self.windows.effective_open

    @callback
    def async_add_listener(self, update_callback: Callable[[], None]) -> CALLBACK_TYPE:
        """Register an entity listener for coordinator state updates."""
        self._listeners.append(update_callback)

        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    def _notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    def options_differ_from_applied(self) -> bool:
        """Return True if entry options changed since this manager last applied them."""
        return dict(self.entry.options) != self._applied_options

    # --- lifecycle ------------------------------------------------------------

    async def async_start(self) -> None:
        """Resolve ZHA device, register listeners/timers, and schedule initial sync."""
        self._resolve_ieee()
        self.temperature.read_initial_state()
        self.windows.start()
        self._setup_listeners()

        if self.hass.is_running:
            await self.async_full_sync()
        else:

            async def _on_ha_started(_event: Event) -> None:
                self._startup_unsub = None
                await self.async_full_sync()

            self._startup_unsub = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, _on_ha_started
            )

    async def async_unload(self) -> None:
        """Cancel all listeners and timers."""
        if self._startup_unsub is not None:
            self._startup_unsub()
            self._startup_unsub = None
        self.windows.cancel()
        self.temperature.cancel()
        while self._unsubs:
            unsub = self._unsubs.pop()
            unsub()

    def _setup_listeners(self) -> None:
        if self.config.external_temp_entity_id is not None:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass,
                    [self.config.external_temp_entity_id],
                    self.temperature.handle_state_change,
                )
            )

        if self.config.window_entity_ids:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass,
                    list(self.config.window_entity_ids),
                    self.windows.handle_state_change,
                )
            )

        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._handle_periodic_temp_refresh,
                timedelta(minutes=self.config.temp_refresh_minutes),
            )
        )

        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._handle_periodic_time_sync,
                timedelta(hours=DEFAULT_TIME_SYNC_HOURS),
            )
        )

    async def _handle_periodic_temp_refresh(self, _now: datetime) -> None:
        if self._full_sync_pending:
            # Earlier full sync could not run (e.g. ZHA device not yet resolved).
            await self.async_full_sync()
            return
        await self.async_sync_temperature(force=True)

    async def _handle_periodic_time_sync(self, _now: datetime) -> None:
        await self.async_sync_time()

    # --- ZHA resolution and writes -------------------------------------------

    def _resolve_ieee(self) -> str | None:
        try:
            self.ieee = resolve_ieee_for_entity(
                self.hass,
                self.config.climate_entity_id,
                self.config.ieee_override,
            )
            return self.ieee
        except ZhaDeviceResolutionError as err:
            self._record_error(str(err))
            self.ieee = None
            return None

    def _ensure_ieee(self) -> str | None:
        if self.ieee is not None:
            return self.ieee
        return self._resolve_ieee()

    async def _write_temperature(self, temp_c: float) -> bool:
        ieee = self._ensure_ieee()
        if ieee is None:
            return False
        try:
            await self.client.async_write_external_temperature(ieee, temp_c)
            self._record_ok()
            return True
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Temperature sync failed: {err}")
            return False

    async def _write_window_state(self, is_open: bool) -> bool:
        ieee = self._ensure_ieee()
        if ieee is None:
            return False
        try:
            await self.client.async_write_external_window_open(ieee, is_open)
            self._record_ok()
            return True
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Window sync failed: {err}")
            return False

    # --- synchronization ------------------------------------------------------

    async def async_sync_temperature(self, *, force: bool = True) -> None:
        """Push external temperature sensor reading, or disable it if no sensor is set."""
        if self.temperature.enabled:
            await self.temperature.sync(force=force)
            return
        await self._async_disable_external_temperature()

    async def _async_disable_external_temperature(self) -> None:
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_disable_external_temperature(ieee)
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Disabling external temperature failed: {err}")

    async def async_sync_time(self) -> None:
        """Synchronize TRV RTC clock and timezone."""
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_sync_time(ieee, dt_util.now())
            self.last_time_sync_at = dt_util.utcnow()
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Time sync failed: {err}")

    async def async_sync_settings(self) -> None:
        """Write hardware configuration attributes to Danfoss Ally."""
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_write_radiator_covered(
                ieee, self.config.radiator_covered
            )
            await self.client.async_write_programming_mode(
                ieee, self.config.schedule_enabled
            )
            await self.client.async_write_child_lock(ieee, self.config.child_lock)
            await self.client.async_write_viewing_direction(
                ieee, self.config.viewing_direction_flipped
            )
            await self.client.async_write_setpoint_limits(
                ieee, self.config.min_temp, self.config.max_temp
            )
            await self.client.async_write_exercise_day(ieee, self.config.exercise_day)
            await self.client.async_write_exercise_time(
                ieee, self.config.exercise_minutes
            )
            self.last_settings_sync_at = dt_util.utcnow()
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Settings sync failed: {err}")

    async def async_sync_schedule(self) -> None:
        """Sync TRV time and push weekly schedule to Danfoss Ally memory."""
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_sync_time(ieee, dt_util.now())
            self.last_time_sync_at = dt_util.utcnow()
            await self.client.async_push_weekly_schedule(
                ieee, self.config.weekly_schedule
            )
            await self.client.async_write_programming_mode(
                ieee, self.config.schedule_enabled
            )
            self.last_schedule_sync_at = dt_util.utcnow()
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Schedule sync failed: {err}")

    async def async_full_sync(self) -> None:
        """Run complete synchronization of settings, schedule, temp, and windows."""
        ieee = self._ensure_ieee()
        if ieee is None:
            self._full_sync_pending = True
            return
        self._full_sync_pending = False
        await self.async_sync_settings()
        await self.async_sync_schedule()
        await self.async_sync_temperature(force=True)
        if self.config.window_entity_ids:
            await self.windows.async_apply_current()

    # --- switch entity actions -----------------------------------------------

    async def async_set_schedule_enabled(self, enabled: bool) -> None:
        """Toggle internal TRV schedule mode from switch entity."""
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_write_programming_mode(ieee, enabled)
            self.config = replace(self.config, schedule_enabled=enabled)
            self._persist_option(CONF_SCHEDULE_ENABLED, enabled)
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Toggle schedule failed: {err}")

    async def async_set_radiator_covered(self, covered: bool) -> None:
        """Toggle radiator covered flag from switch entity."""
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_write_radiator_covered(ieee, covered)
            self.config = replace(self.config, radiator_covered=covered)
            self._persist_option(CONF_RADIATOR_COVERED, covered)
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Toggle radiator covered failed: {err}")

    async def async_set_child_lock(self, locked: bool) -> None:
        """Toggle child lock from switch entity."""
        ieee = self._ensure_ieee()
        if ieee is None:
            return
        try:
            await self.client.async_write_child_lock(ieee, locked)
            self.config = replace(self.config, child_lock=locked)
            self._persist_option(CONF_CHILD_LOCK, locked)
            self._record_ok()
        except Exception as err:  # noqa: BLE001
            self._record_error(f"Toggle child lock failed: {err}")

    def _persist_option(self, key: str, value: Any) -> None:
        new_options = dict(self.entry.options)
        new_options[key] = value
        if new_options == self.entry.options:
            return  # nothing changed; HA would not fire the update listener anyway
        # Record what we applied *before* writing, so the update listener sees
        # no difference and skips the reload.
        self._applied_options = new_options
        self.hass.config_entries.async_update_entry(self.entry, options=new_options)

    # --- status ----------------------------------------------------------------

    def _record_ok(self) -> None:
        self.last_error = None
        self.last_sync_status = "ok"
        self._notify_listeners()

    def _record_error(self, message: str) -> None:
        _LOGGER.warning("%s (%s)", message, self.config.room_name)
        self.last_error = message
        self.last_sync_status = "error"
        self._notify_listeners()
