"""Binary sensors for Danfoss Ally Room Manager."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AllyRoomConfigEntry
from .core.coordinator import AllyRoomManager
from .entity import AllyRoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AllyRoomConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up room binary sensors."""
    manager = entry.runtime_data
    entities: list[BinarySensorEntity] = [AllyRoomWindowBinarySensor(manager)]
    if manager.external_temp_enabled:
        entities.append(AllyExternalTempStaleBinarySensor(manager))
    async_add_entities(entities)


class AllyRoomWindowBinarySensor(AllyRoomEntity, BinarySensorEntity):
    """Aggregated debounced window open state sent to the TRV."""

    _attr_translation_key = "room_window_open"
    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, manager: AllyRoomManager) -> None:
        super().__init__(manager, "room_window_open")

    @property
    def is_on(self) -> bool:
        return self._manager.effective_window_open

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "raw_windows_open": self._manager.raw_windows_open,
            "window_entities": list(self._manager.config.window_entity_ids),
            "open_delay_s": self._manager.config.window_open_delay,
            "close_delay_s": self._manager.config.window_close_delay,
        }


class AllyExternalTempStaleBinarySensor(AllyRoomEntity, BinarySensorEntity):
    """Warns if external temperature has not been pushed within Danfoss 35m window."""

    _attr_translation_key = "external_temp_stale"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AllyRoomManager) -> None:
        super().__init__(manager, "external_temp_stale")

    @property
    def is_on(self) -> bool:
        return self._manager.external_temp_is_stale
