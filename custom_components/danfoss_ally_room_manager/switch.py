"""Switches for Danfoss Ally Room Manager."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AllyRoomConfigEntry
from .core.coordinator import AllyRoomManager
from .entity import AllyRoomEntity


@dataclass(frozen=True)
class AllySwitchSpec:
    """Descriptor for a TRV hardware toggle switch."""

    key: str
    translation_key: str
    entity_category: EntityCategory | None
    getter: Callable[[AllyRoomManager], bool]
    setter: Callable[[AllyRoomManager, bool], Awaitable[None]]


SWITCH_SPECS = (
    AllySwitchSpec(
        key="schedule_enabled",
        translation_key="schedule_enabled",
        entity_category=None,
        getter=lambda m: m.config.schedule_enabled,
        setter=lambda m, val: m.async_set_schedule_enabled(val),
    ),
    AllySwitchSpec(
        key="radiator_covered",
        translation_key="radiator_covered",
        entity_category=EntityCategory.CONFIG,
        getter=lambda m: m.config.radiator_covered,
        setter=lambda m, val: m.async_set_radiator_covered(val),
    ),
    AllySwitchSpec(
        key="child_lock",
        translation_key="child_lock",
        entity_category=EntityCategory.CONFIG,
        getter=lambda m: m.config.child_lock,
        setter=lambda m, val: m.async_set_child_lock(val),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AllyRoomConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up room control switches."""
    manager = entry.runtime_data
    async_add_entities(AllyRoomSwitch(manager, spec) for spec in SWITCH_SPECS)


class AllyRoomSwitch(AllyRoomEntity, SwitchEntity):
    """Switch controlling a Danfoss Ally TRV setting."""

    def __init__(self, manager: AllyRoomManager, spec: AllySwitchSpec) -> None:
        super().__init__(manager, spec.key)
        self._spec = spec
        self._attr_translation_key = spec.translation_key
        self._attr_entity_category = spec.entity_category

    @property
    def is_on(self) -> bool:
        return self._spec.getter(self._manager)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._spec.setter(self._manager, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._spec.setter(self._manager, False)
