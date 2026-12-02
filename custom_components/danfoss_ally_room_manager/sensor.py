"""Diagnostic and status sensors for Danfoss Ally Room Manager."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AllyRoomConfigEntry
from .const import DAY_KEYS
from .core.coordinator import AllyRoomManager
from .entity import AllyRoomEntity
from .core.models import format_schedule_text


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AllyRoomConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up room sensors."""
    manager = entry.runtime_data
    entities: list[SensorEntity] = [
        AllySyncStatusSensor(manager),
        AllyScheduleSummarySensor(manager),
        AllyTrvIeeeSensor(manager),
    ]
    if manager.external_temp_enabled:
        entities.insert(0, AllyExternalTempSentSensor(manager))
    async_add_entities(entities)


class AllyExternalTempSentSensor(AllyRoomEntity, SensorEntity):
    """Reports the last external temperature pushed to the Danfoss Ally TRV."""

    _attr_translation_key = "external_temp_sent"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, manager: AllyRoomManager) -> None:
        super().__init__(manager, "external_temp_sent")

    @property
    def native_value(self) -> float | None:
        return self._manager.last_temp_sent

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "source_entity": self._manager.config.external_temp_entity_id,
            "current_source_temp": self._manager.current_external_temp,
            "last_sent_at": (
                self._manager.last_temp_sent_at.isoformat()
                if self._manager.last_temp_sent_at
                else None
            ),
        }


class AllySyncStatusSensor(AllyRoomEntity, SensorEntity):
    """Reports synchronization status and last error for the room."""

    _attr_translation_key = "sync_status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AllyRoomManager) -> None:
        super().__init__(manager, "sync_status")

    @property
    def native_value(self) -> str:
        return self._manager.last_sync_status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "last_error": self._manager.last_error,
            "last_schedule_sync_at": (
                self._manager.last_schedule_sync_at.isoformat()
                if self._manager.last_schedule_sync_at
                else None
            ),
            "last_time_sync_at": (
                self._manager.last_time_sync_at.isoformat()
                if self._manager.last_time_sync_at
                else None
            ),
            "last_settings_sync_at": (
                self._manager.last_settings_sync_at.isoformat()
                if self._manager.last_settings_sync_at
                else None
            ),
        }


class AllyScheduleSummarySensor(AllyRoomEntity, SensorEntity):
    """Shows active weekly schedule summary configured for the TRV."""

    _attr_translation_key = "schedule_summary"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AllyRoomManager) -> None:
        super().__init__(manager, "schedule_summary")

    @property
    def native_value(self) -> str:
        summary = self._manager.config.weekly_schedule.summary()
        return summary[:252] + "..." if len(summary) > 255 else summary

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            day_key: format_schedule_text(
                self._manager.config.weekly_schedule.days[day_key]
            )
            for day_key in DAY_KEYS
        }


class AllyTrvIeeeSensor(AllyRoomEntity, SensorEntity):
    """Displays resolved Zigbee IEEE address for the Danfoss Ally TRV."""

    _attr_translation_key = "trv_ieee"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AllyRoomManager) -> None:
        super().__init__(manager, "trv_ieee")

    @property
    def native_value(self) -> str:
        return self._manager.ieee or "unresolved"
