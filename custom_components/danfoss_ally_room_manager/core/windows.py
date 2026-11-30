"""Debounced aggregation of window/door sensors for one room."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime

from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later


class WindowMonitor:
    """Turns raw window sensor states into a debounced 'room window open' state.

    A change is only applied to the TRV after the configured open/close delay,
    and a flap back to the previous state within that delay cancels the change.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        entity_ids: tuple[str, ...],
        open_delay: int,
        close_delay: int,
        write: Callable[[bool], Awaitable[bool]],
        notify: Callable[[], None],
    ) -> None:
        self._hass = hass
        self._entity_ids = entity_ids
        self._open_delay = open_delay
        self._close_delay = close_delay
        self._write = write  # returns True if the TRV accepted the value
        self._notify = notify

        self.raw_open: bool = False
        self.effective_open: bool = False

        self._open_timer: CALLBACK_TYPE | None = None
        self._close_timer: CALLBACK_TYPE | None = None

    def start(self) -> None:
        """Read the initial state without writing anything to the TRV."""
        self.raw_open = self.compute_raw()
        self.effective_open = self.raw_open

    def compute_raw(self) -> bool:
        return any(
            (state := self._hass.states.get(entity_id)) is not None
            and state.state == STATE_ON
            for entity_id in self._entity_ids
        )

    def cancel(self) -> None:
        self._cancel_open_timer()
        self._cancel_close_timer()

    async def async_apply_current(self) -> None:
        """Push the current raw state to the TRV immediately (no debounce)."""
        await self._apply(self.compute_raw())

    @callback
    def handle_state_change(self, _event: Event) -> None:
        raw_open = self.compute_raw()
        if raw_open == self.raw_open:
            return
        self.raw_open = raw_open

        if raw_open:
            self._cancel_close_timer()
            if self.effective_open:
                self._notify()
                return
            if self._open_delay <= 0:
                self._hass.async_create_task(self._apply(True))
            elif self._open_timer is None:
                self._open_timer = async_call_later(
                    self._hass, self._open_delay, self._on_open_delay_elapsed
                )
        else:
            self._cancel_open_timer()
            if not self.effective_open:
                self._notify()
                return
            if self._close_delay <= 0:
                self._hass.async_create_task(self._apply(False))
            elif self._close_timer is None:
                self._close_timer = async_call_later(
                    self._hass, self._close_delay, self._on_close_delay_elapsed
                )

        self._notify()

    async def _apply(self, is_open: bool) -> None:
        if await self._write(is_open):
            self.effective_open = is_open
            self._notify()

    @callback
    def _on_open_delay_elapsed(self, _now: datetime) -> None:
        self._open_timer = None
        if self.compute_raw():
            self._hass.async_create_task(self._apply(True))

    @callback
    def _on_close_delay_elapsed(self, _now: datetime) -> None:
        self._close_timer = None
        if not self.compute_raw():
            self._hass.async_create_task(self._apply(False))

    def _cancel_open_timer(self) -> None:
        if self._open_timer is not None:
            self._open_timer()
            self._open_timer = None

    def _cancel_close_timer(self) -> None:
        if self._close_timer is not None:
            self._close_timer()
            self._close_timer = None
