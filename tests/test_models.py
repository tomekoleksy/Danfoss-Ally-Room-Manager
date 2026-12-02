"""Unit tests for schedule parsing, validation, and ZCL payload helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from custom_components.danfoss_ally_room_manager.const import (  # noqa: E402
    CONF_CLIMATE_ENTITY,
    CONF_EXERCISE_TIME,
    CONF_EXTERNAL_TEMP_ENTITY,
    CONF_PER_DAY_SCHEDULE,
    CONF_ROOM_NAME,
    CONF_SCHEDULE_WEEKEND,
    CONF_SCHEDULE_WORKDAYS,
    CONF_WINDOW_ENTITIES,
)
from custom_components.danfoss_ally_room_manager.core.models import (  # noqa: E402
    RoomConfig,
    ScheduleParseError,
    ScheduleSlot,
    WeeklySchedule,
    build_weekly_schedule_commands,
    celsius_to_centidegrees,
    format_schedule_text,
    is_valid_ieee,
    parse_schedule_text,
    parse_time_of_day,
    zigbee_epoch_seconds,
    zigbee_tz_offset_seconds,
)


class TestScheduleParsing(unittest.TestCase):
    def test_parse_valid_schedule(self) -> None:
        slots = parse_schedule_text("06:00=21.0, 08:30=18.5; 16:00=21,5\n22:30=17.5")
        self.assertEqual(
            slots,
            [
                ScheduleSlot(360, 21.0),
                ScheduleSlot(510, 18.5),
                ScheduleSlot(960, 21.5),
                ScheduleSlot(1350, 17.5),
            ],
        )
        self.assertEqual(
            format_schedule_text(slots),
            "06:00=21.0, 08:30=18.5, 16:00=21.5, 22:30=17.5",
        )

    def test_parse_rejects_empty(self) -> None:
        with self.assertRaises(ScheduleParseError) as ctx:
            parse_schedule_text("   ")
        self.assertEqual(ctx.exception.code, "schedule_empty")

    def test_parse_rejects_more_than_six_transitions(self) -> None:
        with self.assertRaises(ScheduleParseError) as ctx:
            parse_schedule_text(
                "01:00=18, 04:00=19, 07:00=21, 10:00=19, 14:00=20, 18:00=22, 22:00=17"
            )
        self.assertEqual(ctx.exception.code, "schedule_too_many_transitions")

    def test_parse_rejects_non_chronological(self) -> None:
        with self.assertRaises(ScheduleParseError) as ctx:
            parse_schedule_text("08:00=21.0, 07:00=18.0")
        self.assertEqual(ctx.exception.code, "schedule_not_chronological")

    def test_parse_rejects_out_of_range_temp(self) -> None:
        with self.assertRaises(ScheduleParseError) as ctx:
            parse_schedule_text("06:00=40.0")
        self.assertEqual(ctx.exception.code, "schedule_temp_out_of_range")

    def test_parse_rejects_bad_time(self) -> None:
        with self.assertRaises(ScheduleParseError) as ctx:
            parse_schedule_text("24:00=20.0")
        self.assertEqual(ctx.exception.code, "schedule_invalid_time")


class TestZclBuildersAndConversions(unittest.TestCase):
    def test_build_weekly_schedule_groups_workdays_and_weekend(self) -> None:
        workdays = tuple(parse_schedule_text("06:00=21.0, 22:00=17.5"))
        weekend = tuple(parse_schedule_text("08:00=21.5, 23:00=17.5"))
        schedule = WeeklySchedule(
            days={
                "monday": workdays,
                "tuesday": workdays,
                "wednesday": workdays,
                "thursday": workdays,
                "friday": workdays,
                "saturday": weekend,
                "sunday": weekend,
            }
        )
        commands = build_weekly_schedule_commands(schedule)
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0].day_of_week, 62)  # Mon-Fri
        self.assertEqual(commands[0].num_transitions_for_sequence, 2)
        self.assertEqual(
            commands[0].transitions,
            [
                {"transition_time": 360, "heat_setpoint": 2100},
                {"transition_time": 1320, "heat_setpoint": 1750},
            ],
        )
        self.assertEqual(commands[1].day_of_week, 65)  # Sat-Sun

    def test_room_config_merges_options(self) -> None:
        cfg = RoomConfig.from_mapping(
            {
                CONF_ROOM_NAME: "Salon",
                CONF_CLIMATE_ENTITY: "climate.salon_ally",
                CONF_EXTERNAL_TEMP_ENTITY: "sensor.salon_temp",
                CONF_WINDOW_ENTITIES: ["binary_sensor.okno_1", "binary_sensor.okno_2"],
                CONF_PER_DAY_SCHEDULE: False,
                CONF_SCHEDULE_WORKDAYS: "06:30=21.0, 22:30=18.0",
                CONF_SCHEDULE_WEEKEND: "08:00=21.0, 23:00=18.0",
            },
            {
                CONF_ROOM_NAME: "Salon Główny",
            },
        )
        self.assertEqual(cfg.room_name, "Salon Główny")
        self.assertEqual(
            cfg.window_entity_ids, ("binary_sensor.okno_1", "binary_sensor.okno_2")
        )
        self.assertEqual(cfg.weekly_schedule.days["monday"][0].temperature_c, 21.0)
        self.assertEqual(cfg.weekly_schedule.days["sunday"][0].minutes, 480)

    def test_conversions_and_ieee_validation(self) -> None:
        self.assertEqual(celsius_to_centidegrees(21.45), 2145)
        cet = timezone(timedelta(hours=1))
        dt = datetime(2026, 1, 1, 1, 0, 0, tzinfo=cet)
        # 2026-01-01 00:00:00 UTC vs 2000-01-01 00:00:00 UTC
        expected_days = (datetime(2026, 1, 1, tzinfo=timezone.utc) - datetime(2000, 1, 1, tzinfo=timezone.utc)).days
        self.assertEqual(zigbee_epoch_seconds(dt), expected_days * 86400)
        self.assertEqual(zigbee_tz_offset_seconds(dt), 3600)
        self.assertTrue(is_valid_ieee("00:15:8d:00:01:ab:cd:ef"))
        self.assertFalse(is_valid_ieee("00:15:8d"))


class TestOptionalExternalTemperature(unittest.TestCase):
    BASE = {
        CONF_ROOM_NAME: "Kuchnia",
        CONF_CLIMATE_ENTITY: "climate.kuchnia_ally",
    }

    def test_missing_sensor_yields_none(self) -> None:
        cfg = RoomConfig.from_mapping(dict(self.BASE))
        self.assertIsNone(cfg.external_temp_entity_id)

    def test_empty_sensor_yields_none(self) -> None:
        cfg = RoomConfig.from_mapping({**self.BASE, CONF_EXTERNAL_TEMP_ENTITY: "  "})
        self.assertIsNone(cfg.external_temp_entity_id)

    def test_empty_option_overrides_sensor_from_data(self) -> None:
        # Clearing the sensor in the options flow must win over the value in entry.data.
        cfg = RoomConfig.from_mapping(
            {**self.BASE, CONF_EXTERNAL_TEMP_ENTITY: "sensor.kuchnia_temp"},
            {CONF_EXTERNAL_TEMP_ENTITY: ""},
        )
        self.assertIsNone(cfg.external_temp_entity_id)


class TestExerciseTime(unittest.TestCase):
    def test_parse_time_of_day_accepts_hh_mm_and_hh_mm_ss(self) -> None:
        self.assertEqual(parse_time_of_day("11:00"), 660)
        self.assertEqual(parse_time_of_day("06:30:00"), 390)
        self.assertEqual(parse_time_of_day("23:59"), 1439)

    def test_parse_time_of_day_rejects_invalid_values(self) -> None:
        self.assertIsNone(parse_time_of_day("24:00"))
        self.assertIsNone(parse_time_of_day("12:60"))
        self.assertIsNone(parse_time_of_day("noon"))
        self.assertIsNone(parse_time_of_day(None))

    def test_room_config_defaults_exercise_time_to_eleven(self) -> None:
        cfg = RoomConfig.from_mapping(
            {
                CONF_ROOM_NAME: "Salon",
                CONF_CLIMATE_ENTITY: "climate.salon",
                CONF_EXTERNAL_TEMP_ENTITY: "sensor.salon_temp",
            }
        )
        self.assertEqual(cfg.exercise_minutes, 660)

    def test_room_config_uses_configured_exercise_time(self) -> None:
        cfg = RoomConfig.from_mapping(
            {
                CONF_ROOM_NAME: "Salon",
                CONF_CLIMATE_ENTITY: "climate.salon",
                CONF_EXTERNAL_TEMP_ENTITY: "sensor.salon_temp",
                CONF_EXERCISE_TIME: "06:45:00",
            }
        )
        self.assertEqual(cfg.exercise_minutes, 405)


if __name__ == "__main__":
    unittest.main()
