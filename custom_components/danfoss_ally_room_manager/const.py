"""Constants for the Danfoss Ally Room Manager integration."""

from __future__ import annotations

DOMAIN = "danfoss_ally_room_manager"
PLATFORMS = ["binary_sensor", "button", "sensor", "switch"]

# ZHA domain & services
ZHA_DOMAIN = "zha"
ZHA_SERVICE_SET_ATTRIBUTE = "set_zigbee_cluster_attribute"
ZHA_SERVICE_ISSUE_COMMAND = "issue_zigbee_cluster_command"

# Danfoss Zigbee identifiers
DANFOSS_ENDPOINT_ID = 1
DANFOSS_MANUFACTURER_CODE = 0x1246  # 4678

# Zigbee Cluster IDs
CLUSTER_TIME = 0x000A
CLUSTER_THERMOSTAT = 0x0201
CLUSTER_THERMOSTAT_UI = 0x0204

# Time Cluster (0x000A) attributes
ATTR_TIME = 0x0000
ATTR_TIME_ZONE = 0x0002

# Thermostat Cluster (0x0201) standard attributes
ATTR_MIN_HEAT_SETPOINT_LIMIT = 0x0015
ATTR_MAX_HEAT_SETPOINT_LIMIT = 0x0016
ATTR_PROGRAMMING_OPERATION_MODE = 0x0025

# Thermostat Cluster (0x0201) Danfoss manufacturer-specific attributes
ATTR_EXTERNAL_OPEN_WINDOW_DETECTED = 0x4003
ATTR_EXERCISE_DAY_OF_WEEK = 0x4010
ATTR_EXERCISE_TRIGGER_TIME = 0x4011  # minutes since midnight, 0..1439
ATTR_EXTERNAL_MEASURED_ROOM_SENSOR = 0x4015
ATTR_RADIATOR_COVERED = 0x4016
# Raw value written to 0x4015 to stop using an external sensor (-80.00 °C in centidegrees).
# Unverified on hardware; see README. Used when no external temperature sensor is configured.
EXTERNAL_TEMP_DISABLED_RAW = -8000

# Thermostat Cluster (0x0201) commands
CMD_SET_WEEKLY_SCHEDULE = 0x01
SCHEDULE_MODE_HEAT = 0x01

# Thermostat UI Cluster (0x0204) attributes
ATTR_KEYPAD_LOCKOUT = 0x0001
ATTR_VIEWING_DIRECTION = 0x4000  # Danfoss manufacturer-specific

# Config / Options keys
CONF_ROOM_NAME = "room_name"
CONF_CLIMATE_ENTITY = "climate_entity"
CONF_EXTERNAL_TEMP_ENTITY = "external_temp_entity"
CONF_WINDOW_ENTITIES = "window_entities"
CONF_IEEE_OVERRIDE = "ieee_override"

CONF_TEMP_REFRESH_MINUTES = "temp_refresh_minutes"
CONF_TEMP_MIN_DELTA = "temp_min_delta"
CONF_WINDOW_OPEN_DELAY = "window_open_delay"
CONF_WINDOW_CLOSE_DELAY = "window_close_delay"
CONF_RADIATOR_COVERED = "radiator_covered"

CONF_SCHEDULE_ENABLED = "schedule_enabled"
CONF_CHILD_LOCK = "child_lock"
CONF_VIEWING_DIRECTION_FLIPPED = "viewing_direction_flipped"
CONF_MIN_TEMP = "min_temp"
CONF_MAX_TEMP = "max_temp"
CONF_EXERCISE_DAY = "exercise_day"
CONF_EXERCISE_TIME = "exercise_time"

CONF_PER_DAY_SCHEDULE = "per_day_schedule"
CONF_SCHEDULE_WORKDAYS = "schedule_workdays"
CONF_SCHEDULE_WEEKEND = "schedule_weekend"

DAY_KEYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]

# ZCL DayOfWeek bitmask values
DAY_BITMASK = {
    "sunday": 1 << 0,     # 1
    "monday": 1 << 1,     # 2
    "tuesday": 1 << 2,    # 4
    "wednesday": 1 << 3,  # 8
    "thursday": 1 << 4,   # 16
    "friday": 1 << 5,     # 32
    "saturday": 1 << 6,   # 64
}

# Exercise day mapping (0=Sunday .. 6=Saturday, 7=Disabled/Undefined)
EXERCISE_DAY_OPTIONS = {
    "sunday": 0,
    "monday": 1,
    "tuesday": 2,
    "wednesday": 3,
    "thursday": 4,
    "friday": 5,
    "saturday": 6,
    "disabled": 7,
}

# Defaults & bounds
DEFAULT_TEMP_REFRESH_MINUTES = 15
MIN_TEMP_REFRESH_MINUTES = 5
MAX_TEMP_REFRESH_MINUTES = 25

DEFAULT_TEMP_MIN_DELTA = 0.2
DEFAULT_TEMP_MIN_INTERVAL_SECONDS = 30
DEFAULT_WINDOW_OPEN_DELAY = 15
DEFAULT_WINDOW_CLOSE_DELAY = 10

DEFAULT_MIN_TEMP = 5.0
DEFAULT_MAX_TEMP = 30.0
MIN_ALLOWED_TEMP = 5.0
MAX_ALLOWED_TEMP = 35.0
MAX_TRANSITIONS_PER_DAY = 6

DEFAULT_TIME_SYNC_HOURS = 6

# Valve exercise start time (attribute 0x4011), default 11:00
DEFAULT_EXERCISE_TIME = "11:00:00"
DEFAULT_EXERCISE_MINUTES = 11 * 60

DEFAULT_SCHEDULE_WORKDAYS = "06:00=21.0, 08:30=18.5, 16:00=21.5, 22:30=17.5"
DEFAULT_SCHEDULE_WEEKEND = "07:30=21.0, 23:00=17.5"

# Service names
SERVICE_SYNC_SCHEDULE = "sync_schedule"
SERVICE_SYNC_TIME = "sync_time"
SERVICE_SYNC_SETTINGS = "sync_settings"
SERVICE_SYNC_TEMPERATURE = "sync_temperature"
