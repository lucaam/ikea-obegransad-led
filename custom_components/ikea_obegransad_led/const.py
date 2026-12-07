"""Constants of the IKEA OBEGRÄNSAD Led integration."""

from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "ikea_obegransad_led"
NAME: Final = "IKEA OBEGRÄNSAD Led"
# A placeholder, like "version" in manifest.json: the release workflow writes
# the version of the release into both when it builds the zip
# (scripts/release/package.py). The git tag is the only record of a version.
VERSION: Final = "0.0.0"

MANUFACTURER: Final = "IKEA"
MODEL: Final = "OBEGRÄNSAD LED Wall Light"
DEFAULT_NAME: Final = "Ikea OBEGRÄNSAD LED Wall Light"
DEFAULT_HOST: Final = "ikea-led.lan"

PLATFORMS: Final = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.LIGHT,
    Platform.NOTIFY,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
    Platform.UPDATE,
]

SCAN_INTERVAL: Final = timedelta(seconds=30)
#: While the WebSocket is connected the lamp pushes its changes: polling only
#: brings the network details (signal, uptime, memory) and is a safety net.
CONNECTED_SCAN_INTERVAL: Final = timedelta(minutes=5)
#: How often the releases of the firmware are read from GitHub.
FIRMWARE_SCAN_INTERVAL: Final = timedelta(hours=6)

#: Version of the config entries the config flow creates (see
#: async_migrate_entry).
ENTRY_VERSION: Final = 2

# Config entry data (version 2). `host` is homeassistant.const.CONF_HOST.
CONF_WEATHER_LOCATION: Final = "weather_location"
# Options: the board of the lamp (when its firmware does not tell) and the
# credentials of its OTA updates (OTA_USERNAME / OTA_PASSWORD of the build).
CONF_BOARD: Final = "board"
CONF_OTA_USERNAME: Final = "ota_username"
CONF_OTA_PASSWORD: Final = "ota_password"  # noqa: S105 (the option key)
DEFAULT_OTA_USERNAME: Final = "admin"
# The default of the firmware (include/secrets.h), not a secret.
DEFAULT_OTA_PASSWORD: Final = "ikea-led-wall"  # noqa: S105

# Keys of the version 1 entries: the labels of the old setup form were used
# as keys, so the form could not be translated (migrated by
# async_migrate_entry).
LEGACY_CONF_HOST: Final = "Hostname or IP"
LEGACY_CONF_WEATHER_LOCATION: Final = "Weather Location"

# The plugin the lamp switches to before it shows a message.
MESSAGE_PLUGIN: Final = "DDP"

# Effects offered before the lamp reported its plugins.
DEFAULT_EFFECTS: Final = [
    "Draw",
    "Breakout",
    "Snake",
    "GameOfLife",
    "Stars",
    "Lines",
    "Circle",
    "Rain",
    "Firework",
    "Big Clock",
    "Clock",
    "PongClock",
    "Ticking Clock",
    "Weather",
    "Animation",
    "DDP",
]

# Values of `status` in /api/info (enum SYSTEM_STATUS of the firmware).
STATUSES: Final = ("none", "wsbinary", "update", "loading")

# Service actions
SERVICE_SEND_MESSAGE: Final = "send_message"
SERVICE_REMOVE_MESSAGE: Final = "remove_message"
SERVICE_SET_SCHEDULE: Final = "set_schedule"
SERVICE_START_SCHEDULE: Final = "start_schedule"
SERVICE_STOP_SCHEDULE: Final = "stop_schedule"
SERVICE_CLEAR_SCHEDULE: Final = "clear_schedule"
SERVICE_ROTATE_DISPLAY: Final = "rotate_display"
SERVICE_PERSIST_PLUGIN: Final = "persist_plugin"
SERVICE_CLEAR_STORAGE: Final = "clear_storage"
SERVICE_GET_DISPLAY_DATA: Final = "get_display_data"

# Service action fields
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_MESSAGE: Final = "message"
ATTR_MESSAGE_ID: Final = "message_id"
ATTR_REPEAT: Final = "repeat"
ATTR_DELAY: Final = "delay"
ATTR_GRAPH: Final = "graph"
ATTR_MINY: Final = "miny"
ATTR_MAXY: Final = "maxy"
ATTR_DIRECTION: Final = "direction"
ATTR_SCHEDULE: Final = "schedule"

DIRECTION_RIGHT: Final = "right"
DIRECTION_LEFT: Final = "left"
