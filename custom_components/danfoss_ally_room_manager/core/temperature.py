"""Forwarding of an external room temperature sensor to a Danfoss Ally TRV."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
import logging

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from ..const import DEFAULT_TEMP_MIN_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)

# Danfoss falls back to its internal sensor if no external value arrives for 35 min.
EXTERNAL_TEMP_TIMEOUT_SECONDS = 35 * 60


def parse_float_state(state: State | None) -> float | None:
    if state is None or state.state in ("unknown", "unavailable", ""):
        return None
    try:
        return float(state.state)
    except (ValueError, TypeError):
        return None


class TemperatureSync:
    """Rate-limited forwarding of one temperature sensor to one TRV.

    Changes smaller than ``min_delta`` are ignored. Changes arriving inside the
    cooldown window are not dropped: the latest value is sent when the window
    ends. The ``write`` callback performs the ZHA call and returns True on success.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        room_name: str,
        sensor_entity_id: str | None,
        min_delta: float,
        write: Callable[[float], Awaitable[bool]],
        notify: Callable[[], None],
    ) -> None:
        self._hass = hass
        self._room_name = room_name
        self._sensor_entity_id = sensor_entity_id
        self._min_delta = min_delta
        self._write = write
        self._notify = notify

        self.current_temp: float | None = None
        self.last_sent: float | None = None
        self.last_sent_at: datetime | None = None

        self._stale_timer: CALLBACK_TYPE | None = None
        self._deferred_timer: CALLBACK_TYPE | None = None

    @property
    def enabled(self) -> bool:
        """True if an external sensor is configured; otherwise the TRV uses its own."""
        return self._sensor_entity_id is not None

    def read_initial_state(self) -> None:
        if self._sensor_entity_id is None:
            return
        self.current_temp = parse_float_state(
            self._hass.states.get(self._sensor_entity_id)
        )

    @property
    def is_stale(self) -> bool:
        """True if no temperature was accepted by the TRV within the timeout."""
        if not self.enabled:
            return False
        if self.last_sent_at is None:
            return True
        age = (dt_util.utcnow() - self.last_sent_at).total_seconds()
        return age > EXTERNAL_TEMP_TIMEOUT_SECONDS

    def cancel(self) -> None:
        self._cancel_stale_timer()
        self._cancel_deferred_timer()

    @callback
    def handle_state_change(self, event: Event) -> None:
        temp_c = parse_float_state(event.data.get("new_state"))
        if temp_c is None:
            return
        self.current_temp = temp_c
        self._notify()

        if not self._exceeds_min_delta(temp_c):
            return
        if self._cooldown_remaining() > 0:
            self._schedule_deferred()
            return
        self._hass.async_create_task(self.sync(force=False))

    async def sync(self, *, force: bool) -> None:
        """Read the sensor and send it to the TRV (unless rate-limited and not forced)."""
        if self._sensor_entity_id is None:
            return
        temp_c = parse_float_state(self._hass.states.get(self._sensor_entity_id))
        if temp_c is None:
            _LOGGER.debug(
                "Skipping temp sync for %s: sensor %s unavailable",
                self._room_name,
                self._sensor_entity_id,
            )
            return

        self.current_temp = temp_c
        if not force and not self._should_push(temp_c):
            return
        if not await self._write(temp_c):
            return

        self.last_sent = temp_c
        self.last_sent_at = dt_util.utcnow()
        self._arm_stale_timer()

    def _exceeds_min_delta(self, temp_c: float) -> bool:
        if self.last_sent is None:
            return True
        return abs(temp_c - self.last_sent) >= self._min_delta

    def _cooldown_remaining(self) -> float:
        """Seconds until the rate limiter allows the next write."""
        if self.last_sent_at is None:
            return 0.0
        elapsed = (dt_util.utcnow() - self.last_sent_at).total_seconds()
        return max(0.0, DEFAULT_TEMP_MIN_INTERVAL_SECONDS - elapsed)

    def _should_push(self, temp_c: float) -> bool:
        return self._exceeds_min_delta(temp_c) and self._cooldown_remaining() <= 0

    def _schedule_deferred(self) -> None:
        if self._deferred_timer is not None:
            return
        delay = max(self._cooldown_remaining(), 0.1)
        self._deferred_timer = async_call_later(self._hass, delay, self._on_deferred)

    def _cancel_deferred_timer(self) -> None:
        if self._deferred_timer is not None:
            self._deferred_timer()
            self._deferred_timer = None

    @callback
    def _on_deferred(self, _now: datetime) -> None:
        self._deferred_timer = None
        self._hass.async_create_task(self._async_push_deferred())

    async def _async_push_deferred(self) -> None:
        # Timers can fire a hair early relative to utcnow(); re-arm instead of
        # silently dropping the pending value.
        if self._cooldown_remaining() > 0:
            self._schedule_deferred()
            return
        await self.sync(force=False)

    def _arm_stale_timer(self) -> None:
        """Re-evaluate staleness exactly when the timeout is reached."""
        self._cancel_stale_timer()
        if self.last_sent_at is None:
            return
        age = (dt_util.utcnow() - self.last_sent_at).total_seconds()
        delay = max(EXTERNAL_TEMP_TIMEOUT_SECONDS - age, 0.0) + 1.0
        self._stale_timer = async_call_later(self._hass, delay, self._on_stale_timer)

    def _cancel_stale_timer(self) -> None:
        if self._stale_timer is not None:
            self._stale_timer()
            self._stale_timer = None

    @callback
    def _on_stale_timer(self, _now: datetime) -> None:
        self._stale_timer = None
        if self.is_stale:
            self._notify()
        else:
            self._arm_stale_timer()
