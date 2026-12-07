"""Fixtures: a fake lamp (REST client and WebSocket) and a config entry."""

from collections.abc import Callable, Generator
from copy import deepcopy
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ikea_obegransad_led.const import CONF_WEATHER_LOCATION, DOMAIN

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


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components/."""


@pytest.fixture
def info() -> dict[str, Any]:
    """/api/info of the fake lamp (change it before the setup)."""
    return deepcopy(INFO)


@pytest.fixture
def mock_client(info: dict[str, Any]) -> Generator[MagicMock]:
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
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> MockConfigEntry:
    """The integration, set up with the fake lamp."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
