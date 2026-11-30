"""Danfoss Ally Room Manager integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    PLATFORMS,
    SERVICE_SYNC_SCHEDULE,
    SERVICE_SYNC_SETTINGS,
    SERVICE_SYNC_TEMPERATURE,
    SERVICE_SYNC_TIME,
)
from .core.coordinator import AllyRoomManager

_LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from typing import TypeAlias

    AllyRoomConfigEntry: TypeAlias = ConfigEntry[AllyRoomManager]
else:
    AllyRoomConfigEntry = ConfigEntry

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
    }
)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register domain services."""
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AllyRoomConfigEntry) -> bool:
    """Set up Danfoss Ally Room Manager from a config entry."""
    _register_services(hass)

    manager = AllyRoomManager(hass, entry)
    entry.runtime_data = manager

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await manager.async_start()

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AllyRoomConfigEntry) -> bool:
    """Unload a config entry."""
    manager: AllyRoomManager = entry.runtime_data
    await manager.async_unload()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: AllyRoomConfigEntry
) -> None:
    manager: AllyRoomManager = entry.runtime_data
    # Writes we make ourselves (switch toggles) are already applied at runtime;
    # only reload when the options were changed from outside (options flow).
    if not manager.options_differ_from_applied():
        return
    await hass.config_entries.async_reload(entry.entry_id)


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_SYNC_SCHEDULE):
        return

    async def _handle_service(call: ServiceCall) -> None:
        target_entry_id: str | None = call.data.get("entry_id")
        entries = hass.config_entries.async_entries(DOMAIN)
        for entry in entries:
            if target_entry_id and entry.entry_id != target_entry_id:
                continue
            manager: AllyRoomManager | None = getattr(entry, "runtime_data", None)
            if manager is None:
                continue
            if call.service == SERVICE_SYNC_SCHEDULE:
                await manager.async_sync_schedule()
            elif call.service == SERVICE_SYNC_TIME:
                await manager.async_sync_time()
            elif call.service == SERVICE_SYNC_SETTINGS:
                await manager.async_sync_settings()
            elif call.service == SERVICE_SYNC_TEMPERATURE:
                await manager.async_sync_temperature(force=True)

    for service_name in (
        SERVICE_SYNC_SCHEDULE,
        SERVICE_SYNC_TIME,
        SERVICE_SYNC_SETTINGS,
        SERVICE_SYNC_TEMPERATURE,
    ):
        hass.services.async_register(
            DOMAIN,
            service_name,
            _handle_service,
            schema=SERVICE_SCHEMA,
        )
