"""Config flow and options flow for Danfoss Ally Room Manager."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_CHILD_LOCK,
    CONF_CLIMATE_ENTITY,
    CONF_EXERCISE_DAY,
    CONF_EXERCISE_TIME,
    CONF_EXTERNAL_TEMP_ENTITY,
    CONF_IEEE_OVERRIDE,
    CONF_MAX_TEMP,
    CONF_MIN_TEMP,
    CONF_PER_DAY_SCHEDULE,
    CONF_RADIATOR_COVERED,
    CONF_ROOM_NAME,
    CONF_SCHEDULE_ENABLED,
    CONF_SCHEDULE_WEEKEND,
    CONF_SCHEDULE_WORKDAYS,
    CONF_TEMP_MIN_DELTA,
    CONF_TEMP_REFRESH_MINUTES,
    CONF_VIEWING_DIRECTION_FLIPPED,
    CONF_WINDOW_CLOSE_DELAY,
    CONF_WINDOW_ENTITIES,
    CONF_WINDOW_OPEN_DELAY,
    DAY_KEYS,
    DEFAULT_EXERCISE_TIME,
    DEFAULT_MAX_TEMP,
    DEFAULT_MIN_TEMP,
    DEFAULT_SCHEDULE_WEEKEND,
    DEFAULT_SCHEDULE_WORKDAYS,
    DEFAULT_TEMP_MIN_DELTA,
    DEFAULT_TEMP_REFRESH_MINUTES,
    DEFAULT_WINDOW_CLOSE_DELAY,
    DEFAULT_WINDOW_OPEN_DELAY,
    DOMAIN,
    EXERCISE_DAY_OPTIONS,
    MAX_ALLOWED_TEMP,
    MAX_TEMP_REFRESH_MINUTES,
    MIN_ALLOWED_TEMP,
    MIN_TEMP_REFRESH_MINUTES,
    ZHA_DOMAIN,
)
from .core.models import ScheduleParseError, is_valid_ieee, parse_schedule_text
from .core.zha_client import ZhaDeviceResolutionError, resolve_ieee_for_entity


def _build_room_schema(defaults: Mapping[str, Any], *, is_options: bool) -> vol.Schema:
    fields: dict[Any, Any] = {
        vol.Required(CONF_ROOM_NAME, default=defaults.get(CONF_ROOM_NAME, "")): str,
    }
    if not is_options:
        fields[
            vol.Required(
                CONF_CLIMATE_ENTITY,
                default=defaults.get(CONF_CLIMATE_ENTITY, ""),
            )
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="climate", integration=ZHA_DOMAIN)
        )

    fields[
        vol.Optional(
            CONF_EXTERNAL_TEMP_ENTITY,
            description={
                "suggested_value": defaults.get(CONF_EXTERNAL_TEMP_ENTITY) or None
            },
        )
    ] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
    )
    fields[
        vol.Optional(
            CONF_WINDOW_ENTITIES,
            default=list(defaults.get(CONF_WINDOW_ENTITIES, [])),
        )
    ] = selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain="binary_sensor",
            device_class=["window", "door", "opening"],
            multiple=True,
        )
    )
    fields[
        vol.Optional(
            CONF_IEEE_OVERRIDE,
            default=defaults.get(CONF_IEEE_OVERRIDE, ""),
        )
    ] = str
    return vol.Schema(fields)


def _build_behavior_schema(
    defaults: Mapping[str, Any], *, with_temperature: bool
) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_temperature:
        fields[
            vol.Required(
                CONF_TEMP_REFRESH_MINUTES,
                default=defaults.get(
                    CONF_TEMP_REFRESH_MINUTES, DEFAULT_TEMP_REFRESH_MINUTES
                ),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_TEMP_REFRESH_MINUTES,
                max=MAX_TEMP_REFRESH_MINUTES,
                step=1,
                unit_of_measurement="min",
                mode=selector.NumberSelectorMode.BOX,
            )
        )
        fields[
            vol.Required(
                CONF_TEMP_MIN_DELTA,
                default=defaults.get(CONF_TEMP_MIN_DELTA, DEFAULT_TEMP_MIN_DELTA),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0.1,
                max=2.0,
                step=0.1,
                unit_of_measurement="°C",
                mode=selector.NumberSelectorMode.BOX,
            )
        )
    fields[
        vol.Required(
            CONF_WINDOW_OPEN_DELAY,
            default=defaults.get(CONF_WINDOW_OPEN_DELAY, DEFAULT_WINDOW_OPEN_DELAY),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0,
            max=300,
            step=5,
            unit_of_measurement="s",
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_WINDOW_CLOSE_DELAY,
            default=defaults.get(CONF_WINDOW_CLOSE_DELAY, DEFAULT_WINDOW_CLOSE_DELAY),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0,
            max=300,
            step=5,
            unit_of_measurement="s",
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_RADIATOR_COVERED,
            default=defaults.get(CONF_RADIATOR_COVERED, False),
        )
    ] = selector.BooleanSelector()
    return vol.Schema(fields)


def _build_device_settings_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SCHEDULE_ENABLED,
                default=defaults.get(CONF_SCHEDULE_ENABLED, True),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_CHILD_LOCK,
                default=defaults.get(CONF_CHILD_LOCK, False),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_VIEWING_DIRECTION_FLIPPED,
                default=defaults.get(CONF_VIEWING_DIRECTION_FLIPPED, False),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_MIN_TEMP,
                default=defaults.get(CONF_MIN_TEMP, DEFAULT_MIN_TEMP),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_ALLOWED_TEMP,
                    max=25.0,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_MAX_TEMP,
                default=defaults.get(CONF_MAX_TEMP, DEFAULT_MAX_TEMP),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=10.0,
                    max=MAX_ALLOWED_TEMP,
                    step=0.5,
                    unit_of_measurement="°C",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_EXERCISE_DAY,
                default=defaults.get(CONF_EXERCISE_DAY, "thursday"),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(EXERCISE_DAY_OPTIONS.keys()),
                    translation_key="exercise_day",
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(
                CONF_EXERCISE_TIME,
                default=defaults.get(CONF_EXERCISE_TIME, DEFAULT_EXERCISE_TIME),
            ): selector.TimeSelector(),
        }
    )


def _build_schedule_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_PER_DAY_SCHEDULE,
                default=defaults.get(CONF_PER_DAY_SCHEDULE, False),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_SCHEDULE_WORKDAYS,
                default=defaults.get(CONF_SCHEDULE_WORKDAYS, DEFAULT_SCHEDULE_WORKDAYS),
            ): selector.TextSelector(),
            vol.Required(
                CONF_SCHEDULE_WEEKEND,
                default=defaults.get(CONF_SCHEDULE_WEEKEND, DEFAULT_SCHEDULE_WEEKEND),
            ): selector.TextSelector(),
        }
    )


def _build_daily_schedule_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    workdays_default = defaults.get(CONF_SCHEDULE_WORKDAYS, DEFAULT_SCHEDULE_WORKDAYS)
    weekend_default = defaults.get(CONF_SCHEDULE_WEEKEND, DEFAULT_SCHEDULE_WEEKEND)
    fields: dict[Any, Any] = {}
    for idx, day_key in enumerate(DAY_KEYS):
        fallback = workdays_default if idx < 5 else weekend_default
        fields[vol.Required(day_key, default=defaults.get(day_key, fallback))] = (
            selector.TextSelector()
        )
    return vol.Schema(fields)


def _validate_room_step(
    hass: HomeAssistant,
    user_input: dict[str, Any],
    climate_entity_id: str,
) -> dict[str, str]:
    errors: dict[str, str] = {}
    ieee_override = str(user_input.get(CONF_IEEE_OVERRIDE, "") or "").strip()
    if ieee_override:
        if not is_valid_ieee(ieee_override):
            errors[CONF_IEEE_OVERRIDE] = "invalid_ieee"
        return errors

    try:
        resolve_ieee_for_entity(hass, climate_entity_id)
    except ZhaDeviceResolutionError:
        errors["base"] = "not_zha_device"
    return errors


def _validate_schedule_fields(
    user_input: Mapping[str, Any], keys: list[str]
) -> dict[str, str]:
    errors: dict[str, str] = {}
    for key in keys:
        try:
            parse_schedule_text(str(user_input.get(key, "")))
        except ScheduleParseError as err:
            errors[key] = err.code
    return errors


class AllyRoomConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Danfoss Ally Room Manager."""

    VERSION = 1

    def __init__(self) -> None:
        self._collected: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> AllyRoomOptionsFlow:
        """Return the options flow handler."""
        return AllyRoomOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1: Select room name, TRV climate entity, temp sensor, and window sensors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            climate_entity_id = user_input[CONF_CLIMATE_ENTITY]
            errors = _validate_room_step(self.hass, user_input, climate_entity_id)
            if not errors:
                await self.async_set_unique_id(climate_entity_id)
                self._abort_if_unique_id_configured()
                self._collected.update(user_input)
                return await self.async_step_behavior()

        defaults = {**self._collected, **(user_input or {})}
        return self.async_show_form(
            step_id="user",
            data_schema=_build_room_schema(defaults, is_options=False),
            errors=errors,
        )

    async def async_step_behavior(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2: Configure external temperature sync and window delays."""
        if user_input is not None:
            self._collected.update(user_input)
            return await self.async_step_device_settings()

        return self.async_show_form(
            step_id="behavior",
            data_schema=_build_behavior_schema(
                self._collected,
                with_temperature=bool(self._collected.get(CONF_EXTERNAL_TEMP_ENTITY)),
            ),
        )

    async def async_step_device_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 3: Configure Danfoss Ally hardware settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if float(user_input[CONF_MIN_TEMP]) > float(user_input[CONF_MAX_TEMP]):
                errors[CONF_MIN_TEMP] = "min_greater_than_max"
            else:
                self._collected.update(user_input)
                return await self.async_step_schedule()

        defaults = {**self._collected, **(user_input or {})}
        return self.async_show_form(
            step_id="device_settings",
            data_schema=_build_device_settings_schema(defaults),
            errors=errors,
        )

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 4: Configure workday and weekend schedules."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule_fields(
                user_input, [CONF_SCHEDULE_WORKDAYS, CONF_SCHEDULE_WEEKEND]
            )
            if not errors:
                self._collected.update(user_input)
                if user_input.get(CONF_PER_DAY_SCHEDULE):
                    return await self.async_step_schedule_daily()
                return self.async_create_entry(
                    title=self._collected[CONF_ROOM_NAME],
                    data=self._collected,
                )

        defaults = {**self._collected, **(user_input or {})}
        return self.async_show_form(
            step_id="schedule",
            data_schema=_build_schedule_schema(defaults),
            errors=errors,
        )

    async def async_step_schedule_daily(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 5 (optional): Configure per-day schedules."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule_fields(user_input, list(DAY_KEYS))
            if not errors:
                self._collected.update(user_input)
                return self.async_create_entry(
                    title=self._collected[CONF_ROOM_NAME],
                    data=self._collected,
                )

        defaults = {**self._collected, **(user_input or {})}
        return self.async_show_form(
            step_id="schedule_daily",
            data_schema=_build_daily_schedule_schema(defaults),
            errors=errors,
        )


class AllyRoomOptionsFlow(config_entries.OptionsFlow):
    """Handle reconfiguring an existing Danfoss Ally room."""

    def __init__(self) -> None:
        self._collected: dict[str, Any] = {}

    def _current_defaults(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options, **self._collected}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Options Step 1: Room name, sensors, and optional IEEE override."""
        errors: dict[str, str] = {}
        defaults = self._current_defaults()
        if user_input is not None:
            climate_entity_id = defaults[CONF_CLIMATE_ENTITY]
            errors = _validate_room_step(self.hass, user_input, climate_entity_id)
            if not errors:
                self._collected.update(user_input)
                # A cleared optional field is absent from user_input. Store an
                # explicit empty value: options override data, so omitting the key
                # would silently resurrect the old sensor.
                self._collected[CONF_EXTERNAL_TEMP_ENTITY] = (
                    user_input.get(CONF_EXTERNAL_TEMP_ENTITY) or ""
                )
                return await self.async_step_behavior()

        return self.async_show_form(
            step_id="init",
            data_schema=_build_room_schema(
                {**defaults, **(user_input or {})}, is_options=True
            ),
            errors=errors,
        )

    async def async_step_behavior(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Options Step 2: Sync behavior and delays."""
        if user_input is not None:
            self._collected.update(user_input)
            return await self.async_step_device_settings()

        defaults = self._current_defaults()
        return self.async_show_form(
            step_id="behavior",
            data_schema=_build_behavior_schema(
                defaults,
                with_temperature=bool(defaults.get(CONF_EXTERNAL_TEMP_ENTITY)),
            ),
        )

    async def async_step_device_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Options Step 3: TRV hardware settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if float(user_input[CONF_MIN_TEMP]) > float(user_input[CONF_MAX_TEMP]):
                errors[CONF_MIN_TEMP] = "min_greater_than_max"
            else:
                self._collected.update(user_input)
                return await self.async_step_schedule()

        return self.async_show_form(
            step_id="device_settings",
            data_schema=_build_device_settings_schema(
                {**self._current_defaults(), **(user_input or {})}
            ),
            errors=errors,
        )

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Options Step 4: Weekly schedule."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule_fields(
                user_input, [CONF_SCHEDULE_WORKDAYS, CONF_SCHEDULE_WEEKEND]
            )
            if not errors:
                self._collected.update(user_input)
                if user_input.get(CONF_PER_DAY_SCHEDULE):
                    return await self.async_step_schedule_daily()
                return self._save_options()

        return self.async_show_form(
            step_id="schedule",
            data_schema=_build_schedule_schema(
                {**self._current_defaults(), **(user_input or {})}
            ),
            errors=errors,
        )

    async def async_step_schedule_daily(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Options Step 5 (optional): Per-day schedule."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule_fields(user_input, list(DAY_KEYS))
            if not errors:
                self._collected.update(user_input)
                return self._save_options()

        return self.async_show_form(
            step_id="schedule_daily",
            data_schema=_build_daily_schedule_schema(
                {**self._current_defaults(), **(user_input or {})}
            ),
            errors=errors,
        )

    def _save_options(self) -> FlowResult:
        new_title = self._collected.get(CONF_ROOM_NAME)
        if new_title and new_title != self.config_entry.title:
            self.hass.config_entries.async_update_entry(
                self.config_entry, title=new_title
            )
        return self.async_create_entry(title="", data=self._collected)
