"""Pure Python models, parsers, and ZCL payload builders for Danfoss Ally Room Manager."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any

from ..const import (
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
    DAY_BITMASK,
    DAY_KEYS,
    DEFAULT_EXERCISE_MINUTES,
    DEFAULT_MAX_TEMP,
    DEFAULT_MIN_TEMP,
    DEFAULT_SCHEDULE_WEEKEND,
    DEFAULT_SCHEDULE_WORKDAYS,
    DEFAULT_TEMP_MIN_DELTA,
    DEFAULT_TEMP_REFRESH_MINUTES,
    DEFAULT_WINDOW_CLOSE_DELAY,
    DEFAULT_WINDOW_OPEN_DELAY,
    EXERCISE_DAY_OPTIONS,
    MAX_ALLOWED_TEMP,
    MAX_TRANSITIONS_PER_DAY,
    MIN_ALLOWED_TEMP,
    SCHEDULE_MODE_HEAT,
)

ZIGBEE_EPOCH = datetime(2000, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
_IEEE_PATTERN = re.compile(r"^([0-9a-fA-F]{2}:){7}[0-9a-fA-F]{2}$")
_SLOT_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})\s*=\s*(-?\d+(?:[.,]\d+)?)$")
_TIME_OF_DAY_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


class ScheduleParseError(ValueError):
    """Raised when a schedule string cannot be parsed or violates Danfoss limits."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class ScheduleSlot:
    """Single heating schedule transition within a day."""

    minutes: int
    temperature_c: float

    @property
    def time_str(self) -> str:
        """Return HH:MM representation of minutes past midnight."""
        hours, mins = divmod(self.minutes, 60)
        return f"{hours:02d}:{mins:02d}"

    def to_zcl_transition(self) -> dict[str, int]:
        """Convert to a ZCL WeeklyScheduleTransition mapping."""
        return {
            "transition_time": self.minutes,
            "heat_setpoint": celsius_to_centidegrees(self.temperature_c),
        }


@dataclass(frozen=True)
class WeeklyScheduleCommand:
    """Single ZCL SetWeeklySchedule command payload."""

    day_of_week: int
    mode: int
    num_transitions_for_sequence: int
    transitions: list[dict[str, int]]

    def to_service_params(self) -> dict[str, Any]:
        """Return params dictionary for zha.issue_zigbee_cluster_command."""
        return {
            "num_transitions_for_sequence": self.num_transitions_for_sequence,
            "day_of_week_for_sequence": self.day_of_week,
            "mode_for_sequence": self.mode,
            # ZHA expects a flat list of ints: [time1, setpoint1, time2, setpoint2, ...]
            "values": [
                value
                for transition in self.transitions
                for value in (transition["transition_time"], transition["heat_setpoint"])
            ],
        }


@dataclass(frozen=True)
class WeeklySchedule:
    """Complete 7-day heating schedule."""

    days: dict[str, tuple[ScheduleSlot, ...]]

    def summary(self) -> str:
        """Return compact human-readable summary."""
        workdays = [self.days[d] for d in DAY_KEYS[:5]]
        weekend = [self.days[d] for d in DAY_KEYS[5:]]
        if len(set(workdays)) == 1 and len(set(weekend)) == 1:
            return (
                f"Pn-Pt: {format_schedule_text(workdays[0])} | "
                f"Sb-Nd: {format_schedule_text(weekend[0])}"
            )
        return " | ".join(
            f"{day[:2].capitalize()}: {format_schedule_text(self.days[day])}"
            for day in DAY_KEYS
        )


@dataclass(frozen=True)
class RoomConfig:
    """Normalized room configuration merged from ConfigEntry data and options."""

    room_name: str
    climate_entity_id: str
    external_temp_entity_id: str | None
    window_entity_ids: tuple[str, ...]
    ieee_override: str | None

    temp_refresh_minutes: int
    temp_min_delta: float
    window_open_delay: int
    window_close_delay: int
    radiator_covered: bool

    schedule_enabled: bool
    child_lock: bool
    viewing_direction_flipped: bool
    min_temp: float
    max_temp: float
    exercise_day: str
    exercise_minutes: int

    per_day_schedule: bool
    weekly_schedule: WeeklySchedule
    raw_schedule_fields: dict[str, str]

    @classmethod
    def from_mapping(
        cls,
        data: Mapping[str, Any],
        options: Mapping[str, Any] | None = None,
    ) -> RoomConfig:
        """Merge entry data and options into a validated RoomConfig."""
        merged: dict[str, Any] = dict(data)
        if options:
            merged.update(options)

        per_day = bool(merged.get(CONF_PER_DAY_SCHEDULE, False))
        workdays_raw = str(
            merged.get(CONF_SCHEDULE_WORKDAYS, DEFAULT_SCHEDULE_WORKDAYS)
        ).strip()
        weekend_raw = str(
            merged.get(CONF_SCHEDULE_WEEKEND, DEFAULT_SCHEDULE_WEEKEND)
        ).strip()

        raw_fields: dict[str, str] = {
            CONF_SCHEDULE_WORKDAYS: workdays_raw,
            CONF_SCHEDULE_WEEKEND: weekend_raw,
        }
        days_map: dict[str, tuple[ScheduleSlot, ...]] = {}

        if per_day:
            for idx, day_key in enumerate(DAY_KEYS):
                default_text = workdays_raw if idx < 5 else weekend_raw
                day_text = str(merged.get(day_key, default_text)).strip()
                raw_fields[day_key] = day_text
                days_map[day_key] = tuple(parse_schedule_text(day_text))
        else:
            workday_slots = tuple(parse_schedule_text(workdays_raw))
            weekend_slots = tuple(parse_schedule_text(weekend_raw))
            for idx, day_key in enumerate(DAY_KEYS):
                slots = workday_slots if idx < 5 else weekend_slots
                days_map[day_key] = slots
                raw_fields[day_key] = format_schedule_text(slots)

        external_temp_raw = str(merged.get(CONF_EXTERNAL_TEMP_ENTITY, "") or "").strip()
        external_temp_entity_id = external_temp_raw or None

        ieee_raw = str(merged.get(CONF_IEEE_OVERRIDE, "") or "").strip()
        ieee_override = ieee_raw.lower() if ieee_raw else None

        window_ids = tuple(
            str(entity_id).strip()
            for entity_id in (merged.get(CONF_WINDOW_ENTITIES) or [])
            if str(entity_id).strip()
        )

        exercise_day = str(merged.get(CONF_EXERCISE_DAY, "thursday"))
        if exercise_day not in EXERCISE_DAY_OPTIONS:
            exercise_day = "thursday"

        exercise_minutes = parse_time_of_day(merged.get(CONF_EXERCISE_TIME))
        if exercise_minutes is None:
            exercise_minutes = DEFAULT_EXERCISE_MINUTES

        min_temp = float(merged.get(CONF_MIN_TEMP, DEFAULT_MIN_TEMP))
        max_temp = float(merged.get(CONF_MAX_TEMP, DEFAULT_MAX_TEMP))
        if min_temp > max_temp:
            min_temp, max_temp = max_temp, min_temp

        return cls(
            room_name=str(merged[CONF_ROOM_NAME]).strip(),
            climate_entity_id=str(merged[CONF_CLIMATE_ENTITY]).strip(),
            external_temp_entity_id=external_temp_entity_id,
            window_entity_ids=window_ids,
            ieee_override=ieee_override,
            temp_refresh_minutes=int(
                merged.get(CONF_TEMP_REFRESH_MINUTES, DEFAULT_TEMP_REFRESH_MINUTES)
            ),
            temp_min_delta=float(merged.get(CONF_TEMP_MIN_DELTA, DEFAULT_TEMP_MIN_DELTA)),
            window_open_delay=int(
                merged.get(CONF_WINDOW_OPEN_DELAY, DEFAULT_WINDOW_OPEN_DELAY)
            ),
            window_close_delay=int(
                merged.get(CONF_WINDOW_CLOSE_DELAY, DEFAULT_WINDOW_CLOSE_DELAY)
            ),
            radiator_covered=bool(merged.get(CONF_RADIATOR_COVERED, False)),
            schedule_enabled=bool(merged.get(CONF_SCHEDULE_ENABLED, True)),
            child_lock=bool(merged.get(CONF_CHILD_LOCK, False)),
            viewing_direction_flipped=bool(
                merged.get(CONF_VIEWING_DIRECTION_FLIPPED, False)
            ),
            min_temp=min_temp,
            max_temp=max_temp,
            exercise_day=exercise_day,
            exercise_minutes=exercise_minutes,
            per_day_schedule=per_day,
            weekly_schedule=WeeklySchedule(days=days_map),
            raw_schedule_fields=raw_fields,
        )


def parse_time_of_day(value: Any) -> int | None:
    """Parse 'HH:MM' or 'HH:MM:SS' into minutes since midnight; None if invalid."""
    match = _TIME_OF_DAY_PATTERN.match(str(value or "").strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return hour * 60 + minute


def parse_schedule_text(text: str) -> list[ScheduleSlot]:
    """Parse a schedule string like '06:00=21.0, 08:30=18.5' into ScheduleSlots."""
    cleaned = text.strip()
    if not cleaned:
        raise ScheduleParseError("schedule_empty", "Schedule cannot be empty")

    # Normalize Polish decimal commas (e.g. '16:00=21,5') before splitting entries.
    normalized = re.sub(r"(=\s*-?\d+),(\d+)", r"\1.\2", cleaned)
    raw_parts = [part.strip() for part in re.split(r"[,;\n]+", normalized) if part.strip()]
    if not raw_parts:
        raise ScheduleParseError("schedule_empty", "Schedule cannot be empty")

    if len(raw_parts) > MAX_TRANSITIONS_PER_DAY:
        raise ScheduleParseError(
            "schedule_too_many_transitions",
            f"Danfoss Ally supports at most {MAX_TRANSITIONS_PER_DAY} transitions per day",
        )

    slots: list[ScheduleSlot] = []
    previous_minutes = -1
    for part in raw_parts:
        match = _SLOT_PATTERN.match(part)
        if not match:
            raise ScheduleParseError(
                "schedule_invalid_format",
                f"Invalid transition '{part}'. Expected format HH:MM=TEMP",
            )
        hour = int(match.group(1))
        minute = int(match.group(2))
        temp_c = float(match.group(3).replace(",", "."))

        if hour < 0 or hour > 23 or minute < 0 or minute > 59:
            raise ScheduleParseError(
                "schedule_invalid_time",
                f"Invalid time '{hour:02d}:{minute:02d}'",
            )

        total_minutes = hour * 60 + minute
        if total_minutes <= previous_minutes:
            raise ScheduleParseError(
                "schedule_not_chronological",
                "Transitions must be strictly chronological",
            )
        previous_minutes = total_minutes

        if temp_c < MIN_ALLOWED_TEMP or temp_c > MAX_ALLOWED_TEMP:
            raise ScheduleParseError(
                "schedule_temp_out_of_range",
                f"Temperature {temp_c} must be between {MIN_ALLOWED_TEMP} and {MAX_ALLOWED_TEMP}",
            )

        slots.append(ScheduleSlot(minutes=total_minutes, temperature_c=round(temp_c, 1)))

    return slots


def format_schedule_text(slots: tuple[ScheduleSlot, ...] | list[ScheduleSlot]) -> str:
    """Format ScheduleSlots back into canonical 'HH:MM=TEMP' text."""
    return ", ".join(f"{slot.time_str}={slot.temperature_c:.1f}" for slot in slots)


def build_weekly_schedule_commands(
    weekly_schedule: WeeklySchedule,
) -> list[WeeklyScheduleCommand]:
    """Group identical daily schedules into minimal ZCL SetWeeklySchedule commands."""
    grouped: dict[tuple[ScheduleSlot, ...], int] = {}
    for day_key in DAY_KEYS:
        slots = weekly_schedule.days[day_key]
        grouped[slots] = grouped.get(slots, 0) | DAY_BITMASK[day_key]

    commands: list[WeeklyScheduleCommand] = []
    for slots, day_mask in grouped.items():
        commands.append(
            WeeklyScheduleCommand(
                day_of_week=day_mask,
                mode=SCHEDULE_MODE_HEAT,
                num_transitions_for_sequence=len(slots),
                transitions=[slot.to_zcl_transition() for slot in slots],
            )
        )
    return commands


def celsius_to_centidegrees(temp_c: float) -> int:
    """Convert degrees Celsius to ZCL 0.01°C integer representation."""
    return int(round(temp_c * 100))


def zigbee_epoch_seconds(now: datetime) -> int:
    """Convert aware datetime to seconds elapsed since 2000-01-01 00:00:00 UTC."""
    if now.tzinfo is None:
        now_utc = now.replace(tzinfo=timezone.utc)
    else:
        now_utc = now.astimezone(timezone.utc)
    return max(0, int((now_utc - ZIGBEE_EPOCH).total_seconds()))


def zigbee_tz_offset_seconds(now_local: datetime) -> int:
    """Return ZCL TimeZone offset in seconds east of UTC (e.g. +3600 for CET)."""
    if now_local.tzinfo is None:
        return 0
    offset = now_local.utcoffset()
    return int(offset.total_seconds()) if offset is not None else 0


def is_valid_ieee(value: str) -> bool:
    """Return True if value matches an 8-byte colon-separated Zigbee IEEE address."""
    return bool(_IEEE_PATTERN.match(value.strip()))
