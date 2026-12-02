"""ZHA service adapter for Danfoss Ally eTRV Zigbee clusters."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from ..const import (
    EXTERNAL_TEMP_DISABLED_RAW,
    ATTR_EXERCISE_DAY_OF_WEEK,
    ATTR_EXERCISE_TRIGGER_TIME,
    ATTR_EXTERNAL_MEASURED_ROOM_SENSOR,
    ATTR_EXTERNAL_OPEN_WINDOW_DETECTED,
    ATTR_KEYPAD_LOCKOUT,
    ATTR_MAX_HEAT_SETPOINT_LIMIT,
    ATTR_MIN_HEAT_SETPOINT_LIMIT,
    ATTR_PROGRAMMING_OPERATION_MODE,
    ATTR_RADIATOR_COVERED,
    ATTR_TIME,
    ATTR_TIME_ZONE,
    ATTR_VIEWING_DIRECTION,
    CLUSTER_THERMOSTAT,
    CLUSTER_THERMOSTAT_UI,
    CLUSTER_TIME,
    CMD_SET_WEEKLY_SCHEDULE,
    DANFOSS_ENDPOINT_ID,
    DANFOSS_MANUFACTURER_CODE,
    EXERCISE_DAY_OPTIONS,
    ZHA_DOMAIN,
    ZHA_SERVICE_ISSUE_COMMAND,
    ZHA_SERVICE_SET_ATTRIBUTE,
)
from .models import (
    WeeklySchedule,
    build_weekly_schedule_commands,
    celsius_to_centidegrees,
    is_valid_ieee,
    zigbee_epoch_seconds,
    zigbee_tz_offset_seconds,
)

_LOGGER = logging.getLogger(__name__)


class ZhaDeviceResolutionError(Exception):
    """Raised when a ZHA IEEE address cannot be resolved for an entity."""


def resolve_ieee_for_entity(
    hass: HomeAssistant,
    entity_id: str,
    ieee_override: str | None = None,
) -> str:
    """Resolve the Zigbee IEEE address for a ZHA climate entity."""
    if ieee_override:
        return ieee_override.lower()

    ent_reg = er.async_get(hass)
    entity_entry = ent_reg.async_get(entity_id)
    if entity_entry is None:
        raise ZhaDeviceResolutionError(
            f"Entity '{entity_id}' was not found in the Home Assistant entity registry"
        )
    if not entity_entry.device_id:
        raise ZhaDeviceResolutionError(
            f"Entity '{entity_id}' is not linked to any Home Assistant device"
        )

    dev_reg = dr.async_get(hass)
    device_entry = dev_reg.async_get(entity_entry.device_id)
    if device_entry is None:
        raise ZhaDeviceResolutionError(
            f"Device '{entity_entry.device_id}' for '{entity_id}' was not found"
        )

    for domain, identifier in device_entry.identifiers:
        if domain == ZHA_DOMAIN and is_valid_ieee(identifier):
            return identifier.lower()

    for conn_type, conn_id in device_entry.connections:
        if conn_type in ("zigbee", "mac") and is_valid_ieee(conn_id):
            return conn_id.lower()

    raise ZhaDeviceResolutionError(
        f"Device for '{entity_id}' does not expose a ZHA IEEE identifier. "
        "Provide an IEEE override in integration options if needed."
    )


class ZhaDanfossClient:
    """Thin async client wrapping ZHA cluster calls for Danfoss Ally TRVs."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def async_set_attribute(
        self,
        ieee: str,
        cluster_id: int,
        attribute_id: int,
        value: Any,
        *,
        manufacturer: int | None = None,
        cluster_type: str = "in",
        endpoint_id: int = DANFOSS_ENDPOINT_ID,
    ) -> None:
        """Write a single ZCL attribute via zha.set_zigbee_cluster_attribute."""
        service_data: dict[str, Any] = {
            "ieee": ieee,
            "endpoint_id": endpoint_id,
            "cluster_id": cluster_id,
            "cluster_type": cluster_type,
            "attribute": attribute_id,
            "value": value,
        }
        if manufacturer is not None:
            service_data["manufacturer"] = manufacturer

        _LOGGER.debug(
            "ZHA set attribute ieee=%s cluster=0x%04x attr=0x%04x value=%s mfg=%s",
            ieee,
            cluster_id,
            attribute_id,
            value,
            manufacturer,
        )
        await self._hass.services.async_call(
            ZHA_DOMAIN,
            ZHA_SERVICE_SET_ATTRIBUTE,
            service_data,
            blocking=True,
        )

    async def async_issue_command(
        self,
        ieee: str,
        cluster_id: int,
        command_id: int,
        params: dict[str, Any],
        *,
        command_type: str = "server",
        cluster_type: str = "in",
        endpoint_id: int = DANFOSS_ENDPOINT_ID,
    ) -> None:
        """Issue a ZCL command via zha.issue_zigbee_cluster_command."""
        service_data: dict[str, Any] = {
            "ieee": ieee,
            "endpoint_id": endpoint_id,
            "cluster_id": cluster_id,
            "cluster_type": cluster_type,
            "command": command_id,
            "command_type": command_type,
            "params": params,
        }
        _LOGGER.debug(
            "ZHA issue command ieee=%s cluster=0x%04x cmd=0x%02x params=%s",
            ieee,
            cluster_id,
            command_id,
            params,
        )
        await self._hass.services.async_call(
            ZHA_DOMAIN,
            ZHA_SERVICE_ISSUE_COMMAND,
            service_data,
            blocking=True,
        )

    async def async_write_external_temperature(self, ieee: str, temp_c: float) -> None:
        """Feed external room temperature (in °C) to Danfoss Ally (0x4015)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_EXTERNAL_MEASURED_ROOM_SENSOR,
            celsius_to_centidegrees(temp_c),
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_disable_external_temperature(self, ieee: str) -> None:
        """Write the disable marker to 0x4015 so the TRV uses its own sensor."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_EXTERNAL_MEASURED_ROOM_SENSOR,
            EXTERNAL_TEMP_DISABLED_RAW,
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_write_external_window_open(self, ieee: str, is_open: bool) -> None:
        """Send external open-window status to Danfoss Ally (0x4003)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_EXTERNAL_OPEN_WINDOW_DETECTED,
            1 if is_open else 0,
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_write_radiator_covered(self, ieee: str, covered: bool) -> None:
        """Set whether radiator is covered/obstructed (0x4016)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_RADIATOR_COVERED,
            1 if covered else 0,
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_write_programming_mode(
        self, ieee: str, schedule_enabled: bool
    ) -> None:
        """Toggle internal TRV schedule mode (0x0025)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_PROGRAMMING_OPERATION_MODE,
            1 if schedule_enabled else 0,
        )

    async def async_write_child_lock(self, ieee: str, locked: bool) -> None:
        """Enable or disable physical keypad lockout (0x0204 / 0x0001)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT_UI,
            ATTR_KEYPAD_LOCKOUT,
            1 if locked else 0,
        )

    async def async_write_viewing_direction(self, ieee: str, flipped: bool) -> None:
        """Flip LCD display orientation (0x0204 / 0x4000)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT_UI,
            ATTR_VIEWING_DIRECTION,
            1 if flipped else 0,
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_write_setpoint_limits(
        self, ieee: str, min_temp: float, max_temp: float
    ) -> None:
        """Write min and max heat setpoint limits to Thermostat cluster."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_MIN_HEAT_SETPOINT_LIMIT,
            celsius_to_centidegrees(min_temp),
        )
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_MAX_HEAT_SETPOINT_LIMIT,
            celsius_to_centidegrees(max_temp),
        )

    async def async_write_exercise_day(self, ieee: str, exercise_day: str) -> None:
        """Set weekly valve exercise day (0x4010)."""
        day_code = EXERCISE_DAY_OPTIONS.get(exercise_day, 4)
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_EXERCISE_DAY_OF_WEEK,
            day_code,
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_write_exercise_time(self, ieee: str, minutes: int) -> None:
        """Set weekly valve exercise start time, minutes since midnight (0x4011)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_THERMOSTAT,
            ATTR_EXERCISE_TRIGGER_TIME,
            minutes,
            manufacturer=DANFOSS_MANUFACTURER_CODE,
        )

    async def async_sync_time(self, ieee: str, now_local: datetime) -> None:
        """Synchronize TRV RTC time and local timezone offset (cluster 0x000A)."""
        await self.async_set_attribute(
            ieee,
            CLUSTER_TIME,
            ATTR_TIME,
            zigbee_epoch_seconds(now_local),
        )
        await self.async_set_attribute(
            ieee,
            CLUSTER_TIME,
            ATTR_TIME_ZONE,
            zigbee_tz_offset_seconds(now_local),
        )

    async def async_push_weekly_schedule(
        self, ieee: str, weekly_schedule: WeeklySchedule
    ) -> None:
        """Write the full weekly schedule into Danfoss Ally memory."""
        for command in build_weekly_schedule_commands(weekly_schedule):
            await self.async_issue_command(
                ieee,
                CLUSTER_THERMOSTAT,
                CMD_SET_WEEKLY_SCHEDULE,
                command.to_service_params(),
            )
