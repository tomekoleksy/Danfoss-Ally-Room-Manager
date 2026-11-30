"""Shared base entity for Danfoss Ally Room Manager."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .core.coordinator import AllyRoomManager


class AllyRoomEntity(Entity):
    """Base entity attached to a configured Danfoss Ally room device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: AllyRoomManager, key: str) -> None:
        self._manager = manager
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry.entry_id)},
            name=manager.config.room_name,
            manufacturer="Danfoss (Room Manager)",
            model="Danfoss Ally Room Controller",
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates."""
        self.async_on_remove(
            self._manager.async_add_listener(self.async_write_ha_state)
        )
