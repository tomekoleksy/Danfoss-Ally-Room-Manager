"""Minimal Home Assistant module stubs for running unit tests without HA installed."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import sys
import types
from typing import Any, Callable


@dataclass
class FakeState:
    entity_id: str
    state: str
    attributes: dict[str, Any] = field(default_factory=dict)


class FakeStates:
    def __init__(self) -> None:
        self._states: dict[str, FakeState] = {}

    def get(self, entity_id: str) -> FakeState | None:
        return self._states.get(entity_id)

    def set(self, entity_id: str, state: str, attributes: dict[str, Any] | None = None) -> None:
        self._states[entity_id] = FakeState(entity_id, state, attributes or {})


class FakeServices:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any], bool]] = []
        self.error_on_call: Exception | None = None

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, Any] | None = None,
        blocking: bool = False,
    ) -> None:
        if self.error_on_call is not None:
            raise self.error_on_call
        self.calls.append((domain, service, dict(service_data or {}), blocking))


class FakeBus:
    def __init__(self) -> None:
        self.once_listeners: dict[str, list[Callable[..., Any]]] = {}

    def async_listen_once(self, event_type: str, listener: Callable[..., Any]) -> Callable[[], None]:
        self.once_listeners.setdefault(event_type, []).append(listener)

        def _unsub() -> None:
            listeners = self.once_listeners.get(event_type, [])
            if listener in listeners:
                listeners.remove(listener)

        return _unsub


class FakeConfigEntries:
    def __init__(self) -> None:
        self.updated: list[tuple[Any, dict[str, Any]]] = []

    def async_update_entry(self, entry: Any, *, options: dict[str, Any] | None = None, title: str | None = None) -> None:
        if options is not None:
            entry.options = dict(options)
        if title is not None:
            entry.title = title
        self.updated.append((entry, dict(entry.options)))


class FakeHass:
    def __init__(self, is_running: bool = True) -> None:
        self.is_running = is_running
        self.states = FakeStates()
        self.services = FakeServices()
        self.bus = FakeBus()
        self.config_entries = FakeConfigEntries()
        self.tasks: list[asyncio.Task[Any]] = []

    def async_create_task(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coro)
        self.tasks.append(task)
        return task


@dataclass
class FakeConfigEntry:
    entry_id: str
    data: dict[str, Any]
    options: dict[str, Any] = field(default_factory=dict)
    title: str = "Test Room"
    runtime_data: Any = None


@dataclass
class FakeEntityEntry:
    entity_id: str
    device_id: str | None


@dataclass
class FakeDeviceEntry:
    id: str
    identifiers: set[tuple[str, str]] = field(default_factory=set)
    connections: set[tuple[str, str]] = field(default_factory=set)


class FakeEntityRegistry:
    def __init__(self) -> None:
        self.entities: dict[str, FakeEntityEntry] = {}

    def async_get(self, entity_id: str) -> FakeEntityEntry | None:
        return self.entities.get(entity_id)


class FakeDeviceRegistry:
    def __init__(self) -> None:
        self.devices: dict[str, FakeDeviceEntry] = {}

    def async_get(self, device_id: str) -> FakeDeviceEntry | None:
        return self.devices.get(device_id)


class FakeEvent:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data


class FakeTimeTracker:
    """Controllable hook collector for HA event/timer helpers."""

    def __init__(self) -> None:
        self.state_listeners: dict[tuple[str, ...], Callable[[Any], Any]] = {}
        self.interval_listeners: list[tuple[Any, Callable[[datetime], Any]]] = []
        self.delayed_calls: list[tuple[float, Callable[[datetime], Any]]] = []

    def reset(self) -> None:
        self.state_listeners.clear()
        self.interval_listeners.clear()
        self.delayed_calls.clear()


TIME_TRACKER = FakeTimeTracker()


def install_ha_stubs() -> None:
    """Install minimal homeassistant and voluptuous stub packages into sys.modules."""
    if "voluptuous" not in sys.modules:
        vol = types.ModuleType("voluptuous")
        vol.Schema = lambda schema, **kwargs: schema
        vol.Required = lambda key, default=None: key
        vol.Optional = lambda key, default=None: key
        sys.modules["voluptuous"] = vol

    if "homeassistant" in sys.modules:
        return

    ha = types.ModuleType("homeassistant")
    ha_core = types.ModuleType("homeassistant.core")
    ha_const = types.ModuleType("homeassistant.const")
    ha_ce = types.ModuleType("homeassistant.config_entries")
    ha_def = types.ModuleType("homeassistant.data_entry_flow")
    ha_helpers = types.ModuleType("homeassistant.helpers")
    ha_cv = types.ModuleType("homeassistant.helpers.config_validation")
    ha_er = types.ModuleType("homeassistant.helpers.entity_registry")
    ha_dr = types.ModuleType("homeassistant.helpers.device_registry")
    ha_event = types.ModuleType("homeassistant.helpers.event")
    ha_selector = types.ModuleType("homeassistant.helpers.selector")
    ha_util = types.ModuleType("homeassistant.util")
    ha_dt = types.ModuleType("homeassistant.util.dt")

    ha_core.HomeAssistant = FakeHass
    ha_core.State = FakeState
    ha_core.Event = FakeEvent
    ha_core.ServiceCall = object
    ha_core.CALLBACK_TYPE = Callable[[], None]
    ha_core.callback = lambda fn: fn

    ha_const.EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"
    ha_const.STATE_ON = "on"

    class _FakeConfigFlow:
        def __init_subclass__(cls, **kwargs: Any) -> None:
            return None

    ha_ce.ConfigEntry = FakeConfigEntry
    ha_ce.ConfigFlow = _FakeConfigFlow
    ha_ce.OptionsFlow = object
    ha_def.FlowResult = dict
    ha_cv.string = str

    ha_selector.EntitySelector = lambda cfg=None: cfg
    ha_selector.EntitySelectorConfig = lambda **kwargs: kwargs
    ha_selector.NumberSelector = lambda cfg=None: cfg
    ha_selector.NumberSelectorConfig = lambda **kwargs: kwargs
    ha_selector.NumberSelectorMode = types.SimpleNamespace(BOX="box")
    ha_selector.BooleanSelector = lambda: bool
    ha_selector.TextSelector = lambda: str
    ha_selector.SelectSelector = lambda cfg=None: cfg
    ha_selector.SelectSelectorConfig = lambda **kwargs: kwargs
    ha_selector.SelectSelectorMode = types.SimpleNamespace(DROPDOWN="dropdown")

    ha_er._registry = FakeEntityRegistry()
    ha_er.async_get = lambda hass: ha_er._registry
    ha_dr._registry = FakeDeviceRegistry()
    ha_dr.async_get = lambda hass: ha_dr._registry

    def _track_state_change_event(hass, entity_ids, action):
        key = tuple(entity_ids)
        TIME_TRACKER.state_listeners[key] = action

        def _unsub():
            TIME_TRACKER.state_listeners.pop(key, None)

        return _unsub

    def _track_time_interval(hass, action, interval):
        entry = (interval, action)
        TIME_TRACKER.interval_listeners.append(entry)

        def _unsub():
            if entry in TIME_TRACKER.interval_listeners:
                TIME_TRACKER.interval_listeners.remove(entry)

        return _unsub

    def _call_later(hass, delay, action):
        entry = (delay, action)
        TIME_TRACKER.delayed_calls.append(entry)

        def _unsub():
            if entry in TIME_TRACKER.delayed_calls:
                TIME_TRACKER.delayed_calls.remove(entry)

        return _unsub

    ha_event.async_track_state_change_event = _track_state_change_event
    ha_event.async_track_time_interval = _track_time_interval
    ha_event.async_call_later = _call_later

    ha_dt.utcnow = lambda: datetime.now(timezone.utc)
    ha_dt.now = lambda: datetime.now(timezone.utc)

    sys.modules["homeassistant"] = ha
    sys.modules["homeassistant.core"] = ha_core
    sys.modules["homeassistant.const"] = ha_const
    sys.modules["homeassistant.config_entries"] = ha_ce
    sys.modules["homeassistant.data_entry_flow"] = ha_def
    sys.modules["homeassistant.helpers"] = ha_helpers
    sys.modules["homeassistant.helpers.config_validation"] = ha_cv
    sys.modules["homeassistant.helpers.entity_registry"] = ha_er
    sys.modules["homeassistant.helpers.device_registry"] = ha_dr
    sys.modules["homeassistant.helpers.event"] = ha_event
    sys.modules["homeassistant.helpers.selector"] = ha_selector
    sys.modules["homeassistant.util"] = ha_util
    sys.modules["homeassistant.util.dt"] = ha_dt
