"""Action buttons for Danfoss Ally Room Manager."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AllyRoomConfigEntry
from .core.coordinator import AllyRoomManager
from .entity import AllyRoomEntity


@dataclass(frozen=True)
class AllyButtonSpec:
    """Descriptor for an on-demand sync button."""

    key: str
    translation_key: str
    action: Callable[[AllyRoomManager], Awaitable[None]]


BUTTON_SPECS = (
    AllyButtonSpec(
        key="sync_schedule",
        translation_key="sync_schedule",
        action=lambda m: m.async_sync_schedule(),
    ),
    AllyButtonSpec(
        key="sync_time",
        translation_key="sync_time",
        action=lambda m: m.async_sync_time(),
    ),
    AllyButtonSpec(
        key="sync_settings",
        translation_key="sync_settings",
        action=lambda m: m.async_sync_settings(),
    ),
    AllyButtonSpec(
        key="sync_temperature",
        translation_key="sync_temperature",
        action=lambda m: m.async_sync_temperature(force=True),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AllyRoomConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up room action buttons."""
    manager = entry.runtime_data
    async_add_entities(
        AllyRoomButton(manager, spec)
        for spec in BUTTON_SPECS
        if spec.key != "sync_temperature" or manager.external_temp_enabled
    )


class AllyRoomButton(AllyRoomEntity, ButtonEntity):
    """Button triggering immediate ZHA synchronization."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: AllyRoomManager, spec: AllyButtonSpec) -> None:
        super().__init__(manager, spec.key)
        self._spec = spec
        self._attr_translation_key = spec.translation_key

    async def async_press(self) -> None:
        await self._spec.action(self._manager)
