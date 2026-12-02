"""Unit tests for AllyRoomManager coordinator behavior."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.ha_stubs import (
    TIME_TRACKER,
    FakeConfigEntry,
    FakeDeviceEntry,
    FakeEntityEntry,
    FakeEvent,
    FakeHass,
    FakeState,
    install_ha_stubs,
)

install_ha_stubs()

from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402

from custom_components.danfoss_ally_room_manager.const import (  # noqa: E402
    ATTR_EXTERNAL_MEASURED_ROOM_SENSOR,
    ATTR_EXTERNAL_OPEN_WINDOW_DETECTED,
    CONF_CHILD_LOCK,
    CONF_CLIMATE_ENTITY,
    CONF_EXTERNAL_TEMP_ENTITY,
    CONF_RADIATOR_COVERED,
    CONF_ROOM_NAME,
    CONF_SCHEDULE_ENABLED,
    CONF_TEMP_MIN_DELTA,
    CONF_TEMP_REFRESH_MINUTES,
    CONF_WINDOW_CLOSE_DELAY,
    CONF_WINDOW_ENTITIES,
    CONF_WINDOW_OPEN_DELAY,
)
from custom_components.danfoss_ally_room_manager.core.coordinator import (  # noqa: E402
    AllyRoomManager,
)


class TestAllyRoomManager(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        TIME_TRACKER.reset()
        self.hass = FakeHass(is_running=True)
        er.async_get(self.hass).entities.clear()
        dr.async_get(self.hass).devices.clear()

        er.async_get(self.hass).entities["climate.sypialnia"] = FakeEntityEntry(
            entity_id="climate.sypialnia",
            device_id="dev-sypialnia",
        )
        dr.async_get(self.hass).devices["dev-sypialnia"] = FakeDeviceEntry(
            id="dev-sypialnia",
            identifiers={("zha", "11:22:33:44:55:66:77:88")},
        )

        self.hass.states.set("sensor.sypialnia_temp", "20.5")
        self.hass.states.set("binary_sensor.sypialnia_okno_1", "off")
        self.hass.states.set("binary_sensor.sypialnia_okno_2", "off")

        self.entry = FakeConfigEntry(
            entry_id="entry-1",
            data={
                CONF_ROOM_NAME: "Sypialnia",
                CONF_CLIMATE_ENTITY: "climate.sypialnia",
                CONF_EXTERNAL_TEMP_ENTITY: "sensor.sypialnia_temp",
                CONF_WINDOW_ENTITIES: [
                    "binary_sensor.sypialnia_okno_1",
                    "binary_sensor.sypialnia_okno_2",
                ],
                CONF_TEMP_REFRESH_MINUTES: 15,
                CONF_TEMP_MIN_DELTA: 0.3,
                CONF_WINDOW_OPEN_DELAY: 15,
                CONF_WINDOW_CLOSE_DELAY: 10,
                CONF_RADIATOR_COVERED: False,
                CONF_SCHEDULE_ENABLED: True,
                CONF_CHILD_LOCK: False,
            },
        )
        self.manager = AllyRoomManager(self.hass, self.entry)

    async def asyncTearDown(self) -> None:
        await self.manager.async_unload()

    async def test_startup_performs_full_sync_and_registers_timers(self) -> None:
        await self.manager.async_start()

        self.assertEqual(self.manager.ieee, "11:22:33:44:55:66:77:88")
        self.assertEqual(self.manager.last_temp_sent, 20.5)
        self.assertEqual(self.manager.last_sync_status, "ok")
        self.assertFalse(self.manager.effective_window_open)
        self.assertFalse(self.manager.external_temp_is_stale)
        self.assertEqual(len(TIME_TRACKER.interval_listeners), 2)

        temp_calls = [
            c
            for c in self.hass.services.calls
            if c[2].get("attribute") == ATTR_EXTERNAL_MEASURED_ROOM_SENSOR
        ]
        self.assertEqual(len(temp_calls), 1)
        self.assertEqual(temp_calls[0][2]["value"], 2050)

    async def test_temp_change_respects_min_delta_and_periodic_refresh(self) -> None:
        await self.manager.async_start()
        self.hass.services.calls.clear()

        # Simulate elapsed time > 60s so rate limiter allows immediate delta push
        self.manager.temperature.last_sent_at =datetime.now(timezone.utc) - timedelta(seconds=120)

        temp_listener = TIME_TRACKER.state_listeners[("sensor.sypialnia_temp",)]
        # Small delta (0.1 < 0.3) -> ignored
        self.hass.states.set("sensor.sypialnia_temp", "20.6")
        temp_listener(FakeEvent({"new_state": FakeState("sensor.sypialnia_temp", "20.6")}))
        await asyncio.sleep(0)
        self.assertEqual(len(self.hass.services.calls), 0)

        # Large delta (0.4 >= 0.3) -> pushed immediately
        self.hass.states.set("sensor.sypialnia_temp", "20.9")
        temp_listener(FakeEvent({"new_state": FakeState("sensor.sypialnia_temp", "20.9")}))
        await asyncio.sleep(0)
        self.assertEqual(len(self.hass.services.calls), 1)
        self.assertEqual(self.manager.last_temp_sent, 20.9)

        # Periodic refresh pushes even without change
        self.hass.services.calls.clear()
        periodic_temp_cb = TIME_TRACKER.interval_listeners[0][1]
        await periodic_temp_cb(datetime.now(timezone.utc))
        self.assertEqual(len(self.hass.services.calls), 1)

    async def test_multi_window_debounce_and_cancellation(self) -> None:
        await self.manager.async_start()
        self.hass.services.calls.clear()
        TIME_TRACKER.delayed_calls.clear()  # ignore the stale-alarm timer from startup

        win_key =("binary_sensor.sypialnia_okno_1", "binary_sensor.sypialnia_okno_2")
        win_listener = TIME_TRACKER.state_listeners[win_key]

        # Open window 1 -> schedules 15s debounce timer
        self.hass.states.set("binary_sensor.sypialnia_okno_1", "on")
        win_listener(FakeEvent({}))
        self.assertEqual(len(TIME_TRACKER.delayed_calls), 1)
        self.assertEqual(TIME_TRACKER.delayed_calls[0][0], 15)
        self.assertFalse(self.manager.effective_window_open)

        # Close window 1 before delay finishes -> cancels open timer, sends nothing
        self.hass.states.set("binary_sensor.sypialnia_okno_1", "off")
        win_listener(FakeEvent({}))
        self.assertEqual(len(TIME_TRACKER.delayed_calls), 0)
        self.assertEqual(len(self.hass.services.calls), 0)

        # Open window 2 and let debounce elapse -> sends open=1
        self.hass.states.set("binary_sensor.sypialnia_okno_2", "on")
        win_listener(FakeEvent({}))
        _, cb = TIME_TRACKER.delayed_calls.pop(0)
        cb(datetime.now(timezone.utc))
        await asyncio.sleep(0)
        self.assertTrue(self.manager.effective_window_open)
        self.assertEqual(
            self.hass.services.calls[-1][2]["attribute"],
            ATTR_EXTERNAL_OPEN_WINDOW_DETECTED,
        )
        self.assertEqual(self.hass.services.calls[-1][2]["value"], 1)

        # Close window 2 -> schedules 10s close debounce and sends open=0
        self.hass.states.set("binary_sensor.sypialnia_okno_2", "off")
        win_listener(FakeEvent({}))
        self.assertEqual(TIME_TRACKER.delayed_calls[0][0], 10)
        _, close_cb = TIME_TRACKER.delayed_calls.pop(0)
        close_cb(datetime.now(timezone.utc))
        await asyncio.sleep(0)
        self.assertFalse(self.manager.effective_window_open)
        self.assertEqual(self.hass.services.calls[-1][2]["value"], 0)

    async def test_switch_persistence_does_not_mark_options_as_external(self) -> None:
        await self.manager.async_start()
        self.hass.services.calls.clear()

        await self.manager.async_set_child_lock(True)
        self.assertTrue(self.manager.config.child_lock)
        self.assertTrue(self.entry.options[CONF_CHILD_LOCK])
        self.assertFalse(self.manager.options_differ_from_applied())

        # A real options-flow edit (different from what we applied) must reload.
        self.entry.options[CONF_TEMP_MIN_DELTA] = 1.0
        self.assertTrue(self.manager.options_differ_from_applied())

    async def test_redundant_switch_write_does_not_leave_stale_state(self) -> None:
        # Options already contain child_lock=False -> writing False again is a no-op.
        self.entry.options = {CONF_CHILD_LOCK: False}
        self.manager = AllyRoomManager(self.hass, self.entry)
        await self.manager.async_start()
        await self.manager.async_set_child_lock(False)
        self.assertEqual(self.hass.config_entries.updated, [])
        self.assertFalse(self.manager.options_differ_from_applied())

        # Next genuine external options change must still be detected.
        self.entry.options[CONF_TEMP_MIN_DELTA] = 1.0
        self.assertTrue(self.manager.options_differ_from_applied())

    async def test_change_inside_cooldown_is_sent_at_end_of_window(self) -> None:
        await self.manager.async_start()
        self.hass.services.calls.clear()
        TIME_TRACKER.delayed_calls.clear()

        # Last push was 10s ago -> 20s of cooldown left.
        self.manager.temperature.last_sent =20.5
        self.manager.temperature.last_sent_at =datetime.now(timezone.utc) - timedelta(seconds=10)

        temp_listener = TIME_TRACKER.state_listeners[("sensor.sypialnia_temp",)]
        self.hass.states.set("sensor.sypialnia_temp", "21.0")
        temp_listener(FakeEvent({"new_state": FakeState("sensor.sypialnia_temp", "21.0")}))
        await asyncio.sleep(0)
        self.assertEqual(self.hass.services.calls, [])  # not sent yet
        self.assertEqual(len(TIME_TRACKER.delayed_calls), 1)
        delay, deferred_cb = TIME_TRACKER.delayed_calls[0]
        self.assertAlmostEqual(delay, 20.0, delta=1.0)

        # Another change arrives while still waiting -> still only one timer,
        # and the value sent is the latest one.
        self.hass.states.set("sensor.sypialnia_temp", "21.4")
        temp_listener(FakeEvent({"new_state": FakeState("sensor.sypialnia_temp", "21.4")}))
        self.assertEqual(len(TIME_TRACKER.delayed_calls), 1)

        # Fast-forward: window has passed.
        self.manager.temperature.last_sent_at =datetime.now(timezone.utc) - timedelta(seconds=31)
        deferred_cb(datetime.now(timezone.utc))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        temp_calls = [c for c in self.hass.services.calls
                      if c[2].get("attribute") == ATTR_EXTERNAL_MEASURED_ROOM_SENSOR]
        self.assertEqual(len(temp_calls), 1)
        self.assertEqual(temp_calls[0][2]["value"], 2140)
        self.assertEqual(self.manager.last_temp_sent, 21.4)

    async def test_deferred_push_rearms_if_timer_fires_early(self) -> None:
        await self.manager.async_start()
        self.hass.services.calls.clear()
        TIME_TRACKER.delayed_calls.clear()

        self.manager.temperature.last_sent =20.5
        self.manager.temperature.last_sent_at =datetime.now(timezone.utc)  # full cooldown left
        self.hass.states.set("sensor.sypialnia_temp", "21.5")
        temp_listener = TIME_TRACKER.state_listeners[("sensor.sypialnia_temp",)]
        temp_listener(FakeEvent({"new_state": FakeState("sensor.sypialnia_temp", "21.5")}))
        _, deferred_cb = TIME_TRACKER.delayed_calls[0]

        # Real HA removes a fired timer; mirror that in the fake before firing.
        TIME_TRACKER.delayed_calls.pop(0)
        deferred_cb(datetime.now(timezone.utc))  # fires too early
        await asyncio.sleep(0)
        self.assertEqual(self.hass.services.calls, [])
        self.assertEqual(len(TIME_TRACKER.delayed_calls), 1)  # re-armed, not dropped

    async def test_stale_alarm_fires_at_timeout_even_without_sensor_updates(self) -> None:
        await self.manager.async_start()
        TIME_TRACKER.delayed_calls.clear()

        notifications: list[bool] = []
        self.manager.async_add_listener(lambda: notifications.append(self.manager.external_temp_is_stale))

        # Sensor dies: no state changes, no successful pushes.
        self.hass.states.set("sensor.sypialnia_temp", "unavailable")
        self.manager.temperature.last_sent_at =datetime.now(timezone.utc) - timedelta(minutes=34)
        self.manager.temperature._arm_stale_timer()
        delay, stale_cb = TIME_TRACKER.delayed_calls[-1]
        self.assertAlmostEqual(delay, 60.0, delta=2.0)  # 1 min left + 1 s margin

        # Timer fires but the age has not yet crossed 35 min -> re-arm, no alarm yet.
        TIME_TRACKER.delayed_calls.pop()
        stale_cb(datetime.now(timezone.utc))
        self.assertFalse(self.manager.external_temp_is_stale)
        self.assertEqual(len(TIME_TRACKER.delayed_calls), 1)

        # Timer fires after the timeout -> alarm flips and listeners are notified.
        self.manager.temperature.last_sent_at =datetime.now(timezone.utc) - timedelta(minutes=36)
        _, stale_cb = TIME_TRACKER.delayed_calls.pop()
        stale_cb(datetime.now(timezone.utc))
        self.assertTrue(self.manager.external_temp_is_stale)
        self.assertTrue(notifications and notifications[-1])

    async def test_full_sync_retried_when_ieee_resolves_late(self) -> None:
        saved_devices = dict(dr.async_get(self.hass).devices)
        dr.async_get(self.hass).devices.clear()  # ZHA device not ready yet

        await self.manager.async_start()
        self.assertTrue(self.manager._full_sync_pending)
        self.assertEqual(self.manager.last_sync_status, "error")
        self.assertEqual(
            [c for c in self.hass.services.calls
             if c[2].get("attribute") == ATTR_EXTERNAL_MEASURED_ROOM_SENSOR], [])

        # ZHA becomes ready; next periodic temperature refresh must do full sync.
        dr.async_get(self.hass).devices.update(saved_devices)
        self.hass.services.calls.clear()
        periodic_temp_cb = TIME_TRACKER.interval_listeners[0][1]
        await periodic_temp_cb(datetime.now(timezone.utc))

        self.assertFalse(self.manager._full_sync_pending)
        self.assertEqual(self.manager.ieee, "11:22:33:44:55:66:77:88")
        self.assertTrue(any(
            c[2].get("attribute") == ATTR_EXTERNAL_MEASURED_ROOM_SENSOR
            for c in self.hass.services.calls))
        self.assertTrue(any(
            c[1] == "issue_zigbee_cluster_command" for c in self.hass.services.calls))


class TestAllyRoomManagerWithoutExternalSensor(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        TIME_TRACKER.reset()
        self.hass = FakeHass(is_running=True)
        er.async_get(self.hass).entities.clear()
        dr.async_get(self.hass).devices.clear()
        er.async_get(self.hass).entities["climate.kuchnia"] = FakeEntityEntry(
            entity_id="climate.kuchnia",
            device_id="dev-kuchnia",
        )
        dr.async_get(self.hass).devices["dev-kuchnia"] = FakeDeviceEntry(
            id="dev-kuchnia",
            identifiers={("zha", "11:22:33:44:55:66:77:99")},
        )
        self.hass.states.set("binary_sensor.kuchnia_okno", "off")
        self.entry = FakeConfigEntry(
            entry_id="entry-2",
            data={
                CONF_ROOM_NAME: "Kuchnia",
                CONF_CLIMATE_ENTITY: "climate.kuchnia",
                CONF_WINDOW_ENTITIES: ["binary_sensor.kuchnia_okno"],
                CONF_WINDOW_OPEN_DELAY: 0,
                CONF_WINDOW_CLOSE_DELAY: 0,
            },
        )
        self.manager = AllyRoomManager(self.hass, self.entry)

    async def asyncTearDown(self) -> None:
        await self.manager.async_unload()

    async def test_no_temperature_listeners_and_disable_marker_written(self) -> None:
        await self.manager.async_start()

        self.assertFalse(self.manager.external_temp_enabled)
        self.assertEqual(self.manager.last_sync_status, "ok")
        self.assertFalse(self.manager.external_temp_is_stale)
        self.assertNotIn(("sensor.kuchnia_temp",), TIME_TRACKER.state_listeners)

        def temp_values() -> list[int]:
            return [
                c[2]["value"]
                for c in self.hass.services.calls
                if c[2].get("attribute") == ATTR_EXTERNAL_MEASURED_ROOM_SENSOR
            ]

        # Full sync on startup writes the disable marker once.
        self.assertEqual(temp_values(), [-8000])

        self.hass.services.calls.clear()
        await self.manager.async_sync_temperature(force=True)
        self.assertEqual(temp_values(), [-8000])

    async def test_window_sync_still_works_without_sensor(self) -> None:
        await self.manager.async_start()
        window_calls = [
            c
            for c in self.hass.services.calls
            if c[2].get("attribute") == ATTR_EXTERNAL_OPEN_WINDOW_DETECTED
        ]
        self.assertEqual(len(window_calls), 1)


if __name__ == "__main__":
    unittest.main()
