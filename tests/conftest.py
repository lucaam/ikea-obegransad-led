"""Fixtures: a fake lamp (REST client and WebSocket) and a config entry."""

from collections.abc import Callable, Generator
from copy import deepcopy
from typing import Any
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ikea_obegransad_led.const import CONF_WEATHER_LOCATION, DOMAIN
from custom_components.ikea_obegransad_led.firmware import (
    FirmwareRelease,
    parse_releases,
)

HOST = "ikea-led.lan"

#: /api/info of a current firmware (with the power switch).
INFO: dict[str, Any] = {
    "rows": 16,
    "cols": 16,
    "status": 0,
    "plugin": 3,
    "rotation": 1,
    "power": True,
    "baseBrightness": 200,
    "brightness": 200,
    "brightnessSchedule": {
        "enabled": False,
        "startTime": "22:00",
        "endTime": "07:00",
        "brightness": 20,
        "active": False,
    },
    "scheduleActive": False,
    "rssi": -58,
    "uptime": 3600,
    "freeHeap": 123456,
    "ipAddress": "192.168.1.50",
    "macAddress": "AA:BB:CC:DD:EE:FF",
    "resetReason": "poweron",
    "schedule": [{"pluginId": 2, "duration": 60}],
    "plugins": [
        {"id": 1, "name": "Draw"},
        {"id": 2, "name": "Breakout"},
        {"id": 3, "name": "Clock"},
        {"id": 4, "name": "DDP"},
    ],
}


#: Sizes of the official builds (as published for v1.2.0 and v1.0.1).
BUILDS = {
    "1.2.0": {
        "esp32dev": 1563840,
        "esp32-wemos": 1563856,
        "esp32s3": 1490224,
        "nodemcuv2": 761040,
        "d1_mini": 761040,
    },
    "1.0.1": {"esp32dev": 1440704, "esp32-wemos": 1440720, "nodemcuv2": 643984},
}
ASSET_NAMES = {
    "esp32dev": "esp32dev_firmware.bin",
    "esp32-wemos": "ESP32-wemos_firmware.bin",
    "esp32s3": "esp32s3_firmware.bin",
    "nodemcuv2": "nodemcuv2_firmware.bin",
    "d1_mini": "d1_mini_firmware.bin",
}
DOWNLOAD = "https://github.com/ph1p/ikea-led-obegraensad/releases/download"

#: /ota/metadata of an ESP32 DevKit running the official build of v1.0.1.
OTA_METADATA: dict[str, Any] = {
    "hw": "ESP32",
    "ar": True,
    "fwa": 1900544,
    "fsa": 262144,
    "fwu": BUILDS["1.0.1"]["esp32dev"],
}


def releases_payload() -> list[dict[str, Any]]:
    """The GitHub API answer for the firmware releases."""
    return [
        {
            "tag_name": f"v{version}",
            "draft": False,
            "prerelease": False,
            "html_url": f"https://github.com/ph1p/ikea-led-obegraensad/releases/tag/v{version}",
            "body": f"## {version}\n\n* things",
            "assets": [
                {
                    "name": ASSET_NAMES[board],
                    "size": size,
                    "digest": None,
                    "browser_download_url": (
                        f"{DOWNLOAD}/v{version}/{ASSET_NAMES[board]}"
                    ),
                }
                for board, size in builds.items()
            ],
        }
        for version, builds in BUILDS.items()
    ]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components/."""


@pytest.fixture
def entity_registry_enabled_by_default() -> Generator[None]:
    """Create the entities that are disabled by default enabled."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default",
        new_callable=PropertyMock,
        return_value=True,
    ):
        yield


@pytest.fixture(autouse=True)
def mock_releases() -> Generator[AsyncMock]:
    """The firmware releases on GitHub (no network in the tests)."""
    releases: list[FirmwareRelease] = parse_releases(releases_payload())
    with patch(
        "custom_components.ikea_obegransad_led.coordinator.async_fetch_releases",
        return_value=releases,
    ) as fetch:
        yield fetch


@pytest.fixture
def ota_metadata() -> dict[str, Any]:
    """/ota/metadata of the fake lamp (change it before the setup)."""
    return deepcopy(OTA_METADATA)


@pytest.fixture
def info() -> dict[str, Any]:
    """/api/info of the fake lamp (change it before the setup)."""
    return deepcopy(INFO)


@pytest.fixture
def mock_client(
    info: dict[str, Any], ota_metadata: dict[str, Any]
) -> Generator[MagicMock]:
    """The REST client of the integration and of the config flow."""
    with (
        patch(
            "custom_components.ikea_obegransad_led.IkeaObegransadLedApiClient",
            autospec=True,
        ) as client_class,
        patch(
            "custom_components.ikea_obegransad_led.config_flow."
            "IkeaObegransadLedApiClient",
            new=client_class,
        ),
    ):
        client = client_class.return_value
        client.host = HOST
        client.get_info.return_value = info
        client.get_config.return_value = {"weatherLocation": "Milan"}
        client.get_display_data.return_value = bytes(range(256))
        client.set_plugin_by_name.return_value = True
        client.set_weather_location.return_value = True
        client.get_ota_metadata.return_value = ota_metadata
        yield client


@pytest.fixture
def mock_websocket() -> Generator[MagicMock]:
    """The WebSocket of the integration (connected, never pushing by itself)."""
    with patch(
        "custom_components.ikea_obegransad_led.IkeaObegransadWebSocket",
        autospec=True,
    ) as websocket_class:
        websocket = websocket_class.return_value
        websocket.connected = True
        websocket.listen_forever = AsyncMock(return_value=None)
        websocket.rotate_display.return_value = True
        websocket.persist_plugin.return_value = True
        websocket.send_event.return_value = True
        websocket.set_live_preview.return_value = True
        yield websocket


@pytest.fixture
def push(mock_websocket: MagicMock) -> Callable[[dict[str, Any]], None]:
    """Push a WebSocket message to the integration."""

    def push(payload: dict[str, Any]) -> None:
        listener = mock_websocket.set_listener.call_args.args[0]
        listener(payload)

    return push


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """A config entry of the current version."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=HOST,
        title=f"IKEA LED Matrix ({HOST})",
        data={CONF_HOST: HOST, CONF_WEATHER_LOCATION: ""},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> MockConfigEntry:
    """The integration, set up with the fake lamp.

    aioclient_mock first: the HTTP session of Home Assistant (firmware
    downloads) is the mocked one.
    """
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
