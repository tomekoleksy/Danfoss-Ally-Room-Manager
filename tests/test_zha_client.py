"""Unit tests for ZhaDanfossClient and IEEE resolution."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.ha_stubs import (
    FakeDeviceEntry,
    FakeEntityEntry,
    FakeHass,
    install_ha_stubs,
)

install_ha_stubs()

from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402

from custom_components.danfoss_ally_room_manager.const import (  # noqa: E402
    ATTR_EXTERNAL_MEASURED_ROOM_SENSOR,
    ATTR_EXTERNAL_OPEN_WINDOW_DETECTED,
    ATTR_RADIATOR_COVERED,
    ATTR_TIME,
    ATTR_TIME_ZONE,
    ATTR_VIEWING_DIRECTION,
    CLUSTER_THERMOSTAT,
    CLUSTER_THERMOSTAT_UI,
    CLUSTER_TIME,
    CMD_SET_WEEKLY_SCHEDULE,
    DANFOSS_MANUFACTURER_CODE,
    ZHA_DOMAIN,
    ZHA_SERVICE_ISSUE_COMMAND,
    ZHA_SERVICE_SET_ATTRIBUTE,
)
from custom_components.danfoss_ally_room_manager.core.models import (  # noqa: E402
    WeeklySchedule,
    parse_schedule_text,
)
from custom_components.danfoss_ally_room_manager.core.zha_client import (  # noqa: E402
    ZhaDanfossClient,
    ZhaDeviceResolutionError,
    resolve_ieee_for_entity,
)


class TestZhaClient(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.hass = FakeHass()
        er.async_get(self.hass).entities.clear()
        dr.async_get(self.hass).devices.clear()
        self.client = ZhaDanfossClient(self.hass)

    async def test_write_exercise_time_uses_danfoss_manufacturer_attribute(self) -> None:
        await self.client.async_write_exercise_time("aa:bb:cc:dd:ee:ff:00:11", 390)
        domain, service, data, blocking = self.hass.services.calls[-1]
        self.assertEqual(service, "set_zigbee_cluster_attribute")
        self.assertEqual(data["cluster_id"], 0x0201)
        self.assertEqual(data["attribute"], 0x4011)
        self.assertEqual(data["value"], 390)
        self.assertEqual(data["manufacturer"], 0x1246)

    def test_resolve_ieee_from_zha_device_registry(self) -> None:
        er.async_get(self.hass).entities["climate.salon"] = FakeEntityEntry(
            entity_id="climate.salon",
            device_id="dev-1",
        )
        dr.async_get(self.hass).devices["dev-1"] = FakeDeviceEntry(
            id="dev-1",
            identifiers={(ZHA_DOMAIN, "AA:BB:CC:DD:EE:FF:00:11")},
        )
        ieee = resolve_ieee_for_entity(self.hass, "climate.salon")
        self.assertEqual(ieee, "aa:bb:cc:dd:ee:ff:00:11")

    def test_resolve_ieee_raises_for_non_zha_device(self) -> None:
        er.async_get(self.hass).entities["climate.other"] = FakeEntityEntry(
            entity_id="climate.other",
            device_id="dev-2",
        )
        dr.async_get(self.hass).devices["dev-2"] = FakeDeviceEntry(
            id="dev-2",
            identifiers={("mqtt", "zigbee2mqtt_123")},
        )
        with self.assertRaises(ZhaDeviceResolutionError):
            resolve_ieee_for_entity(self.hass, "climate.other")

    async def test_write_danfoss_attributes(self) -> None:
        ieee = "aa:bb:cc:dd:ee:ff:00:11"
        await self.client.async_write_external_temperature(ieee, 21.35)
        await self.client.async_write_external_window_open(ieee, True)
        await self.client.async_write_radiator_covered(ieee, True)
        await self.client.async_write_viewing_direction(ieee, True)

        self.assertEqual(len(self.hass.services.calls), 4)
        self.assertEqual(
            self.hass.services.calls[0],
            (
                ZHA_DOMAIN,
                ZHA_SERVICE_SET_ATTRIBUTE,
                {
                    "ieee": ieee,
                    "endpoint_id": 1,
                    "cluster_id": CLUSTER_THERMOSTAT,
                    "cluster_type": "in",
                    "attribute": ATTR_EXTERNAL_MEASURED_ROOM_SENSOR,
                    "value": 2135,
                    "manufacturer": DANFOSS_MANUFACTURER_CODE,
                },
                True,
            ),
        )
        self.assertEqual(
            self.hass.services.calls[1][2]["attribute"],
            ATTR_EXTERNAL_OPEN_WINDOW_DETECTED,
        )
        self.assertEqual(self.hass.services.calls[1][2]["value"], 1)
        self.assertEqual(self.hass.services.calls[2][2]["attribute"], ATTR_RADIATOR_COVERED)
        self.assertEqual(
            self.hass.services.calls[3][2]["cluster_id"], CLUSTER_THERMOSTAT_UI
        )
        self.assertEqual(self.hass.services.calls[3][2]["attribute"], ATTR_VIEWING_DIRECTION)

    async def test_sync_time_and_weekly_schedule(self) -> None:
        ieee = "aa:bb:cc:dd:ee:ff:00:11"
        tz = timezone(timedelta(hours=1))
        now = datetime(2026, 11, 30, 12, 0, 0, tzinfo=tz)
        await self.client.async_sync_time(ieee, now)

        slots = tuple(parse_schedule_text("06:00=21.0, 22:00=18.0"))
        schedule = WeeklySchedule(
            days={
                "monday": slots,
                "tuesday": slots,
                "wednesday": slots,
                "thursday": slots,
                "friday": slots,
                "saturday": slots,
                "sunday": slots,
            }
        )
        await self.client.async_push_weekly_schedule(ieee, schedule)

        self.assertEqual(self.hass.services.calls[0][2]["cluster_id"], CLUSTER_TIME)
        self.assertEqual(self.hass.services.calls[0][2]["attribute"], ATTR_TIME)
        self.assertEqual(self.hass.services.calls[1][2]["attribute"], ATTR_TIME_ZONE)
        self.assertEqual(self.hass.services.calls[1][2]["value"], 3600)

        cmd_call = self.hass.services.calls[2]
        self.assertEqual(cmd_call[1], ZHA_SERVICE_ISSUE_COMMAND)
        self.assertEqual(cmd_call[2]["command"], CMD_SET_WEEKLY_SCHEDULE)
        self.assertEqual(cmd_call[2]["params"]["day_of_week_for_sequence"], 127)
        self.assertEqual(cmd_call[2]["params"]["mode_for_sequence"], 1)
        self.assertIn("values", cmd_call[2]["params"])
        self.assertEqual(cmd_call[2]["params"]["num_transitions_for_sequence"], 2)


if __name__ == "__main__":
    unittest.main()
