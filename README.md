# Danfoss Ally Room Manager

🇬🇧 English · [🇵🇱 Polski](README.pl.md)

A comprehensive Home Assistant (ZHA) integration for managing a room with a **Danfoss Ally** radiator thermostat:
- periodic and threshold-based forwarding of temperature from an external thermometer (e.g. Xiaomi Miot) to register `0x4015` of the thermostat (avoiding Danfoss's 35-minute timeout),
- aggregation of one or more window sensors (e.g. Aqara T1), with configurable open and close delays, sent to register `0x4003`,
- uploading a **weekly schedule** directly into the thermostat's memory (`set_weekly_schedule` on cluster `0x0201`), plus periodic RTC clock sync (`0x000A`), so the schedule keeps working even when HA is down,
- hardware configuration of the thermostat from one place: covered-radiator mode (`0x4016`), child lock (`0x0204/0x0001`), 180° display rotation (`0x0204/0x4000`), min/max temperature limits (`0x0015`/`0x0016`) and valve exercise day and time (`0x4010`/`0x4011`).

The integration runs as a **background controller** on top of the existing ZHA `climate` entity. It does not create duplicate thermostats; for each room it exposes one device with status sensors, switches and sync buttons.

## Installing in Home Assistant

### Option 1: Manual
Copy the [`custom_components/danfoss_ally_room_manager`](custom_components/danfoss_ally_room_manager) directory to `config/custom_components/danfoss_ally_room_manager` in your Home Assistant installation, then restart Home Assistant.

### Option 2: HACS (custom repository)
1. Push this repository to GitHub.
2. In HACS, choose **Integrations** -> the 3-dot menu -> **Custom repositories**, and add the repository URL with type **Integration**.
3. Install **Danfoss Ally Room Manager** and restart Home Assistant.

## Room configuration (UI)

Go to **Settings -> Devices & services -> Add integration -> Danfoss Ally Room Manager** and configure the room in the wizard (repeat for each of the 3 rooms):
1. **Room and entities:** room name, Danfoss Ally thermostat (ZHA), optionally an external thermometer, window sensor(s) (several can be selected), optionally a manual Zigbee IEEE address (normally detected automatically from ZHA).
2. **Temperature and window sync:** refresh interval (5–25 min, default 15 min) and minimum temperature change for immediate sending (only when an external thermometer is set), window open/close delays, *covered radiator* mode.
3. **Thermostat settings:** enable the schedule in the thermostat, child lock, 180° display rotation, min/max limits, valve exercise day and time.
4. **Weekly schedule:** time slots in the format `HH:MM=TEMP`, for example:
   `06:00=21.0, 08:30=18.5, 16:00=21.5, 22:30=17.5`
   (at most 6 transitions per day, in ascending order; optionally set separately for each of the 7 days).

All settings and schedules can be changed at any time by clicking **Configure** on the selected room.

## Entities created for each room

- **Sensors:**
  - `External temperature sent` (last value sent and the time it was sent),
  - `Sync status` (`ok` / `error`, times of the last syncs and any error),
  - `Schedule summary` (full per-day breakdown in attributes),
  - `TRV IEEE address`.
- **Binary sensors:**
  - `Room window open` (combined window state after delays are applied),
  - `External temperature stale` (alarm if no temperature has been sent for more than 35 min).
- **Switches:**
  - `Internal schedule`, `Radiator covered`, `Child lock`.
- **Buttons:**
  - `Sync schedule now`, `Sync time now`, `Sync settings now`, `Push external temperature now`.

## Services (actions)

Available actions in the `danfoss_ally_room_manager` domain (with an optional `entry_id`; without it they apply to all rooms):
- `danfoss_ally_room_manager.sync_schedule`
- `danfoss_ally_room_manager.sync_time`
- `danfoss_ally_room_manager.sync_settings`
- `danfoss_ally_room_manager.sync_temperature`

## Running tests locally

```bash
python3 -m unittest discover -s tests -v
```
