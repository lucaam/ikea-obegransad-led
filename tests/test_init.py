"""Setup, unload and migration of config entries; the coordinator."""

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.ikea_obegransad_led import async_migrate_entry
from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedConnectionError,
)
from custom_components.ikea_obegransad_led.const import (
    CONF_WEATHER_LOCATION,
    DOMAIN,
    SCAN_INTERVAL,
)

from .conftest import HOST

SENSOR_WIFI = "sensor.ikea_obegransad_led_wall_light_wifi_signal"
SENSOR_WEATHER = "sensor.ikea_obegransad_led_wall_light_weather_location"
SENSOR_PLUGIN = "sensor.ikea_obegransad_led_wall_light_active_plugin"
LIGHT = "light.ikea_obegransad_led_wall_light"


async def test_setup_and_unload(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_websocket: MagicMock
) -> None:
    assert init_integration.state is ConfigEntryState.LOADED
    mock_websocket.listen_forever.assert_awaited_once()
    assert hass.states.get(LIGHT).state == "on"

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    assert init_integration.state is ConfigEntryState.NOT_LOADED
    mock_websocket.disconnect.assert_awaited_once()


async def test_setup_retries_while_the_lamp_cannot_be_reached(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    mock_client.get_info.side_effect = IkeaObegransadLedConnectionError("down")

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    mock_websocket.listen_forever.assert_not_called()


async def test_configured_weather_location_is_sent_to_the_lamp(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_HOST: HOST, CONF_WEATHER_LOCATION: " Rome "}
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    mock_client.set_weather_location.assert_awaited_once_with("Rome")
    assert hass.states.get(SENSOR_WEATHER).state == "Rome"


async def test_weather_location_of_the_lamp_when_none_is_configured(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_client: MagicMock
) -> None:
    mock_client.set_weather_location.assert_not_called()
    assert hass.states.get(SENSOR_WEATHER).state == "Milan"


async def test_a_failed_weather_location_does_not_fail_the_setup(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_HOST: HOST, CONF_WEATHER_LOCATION: "Rome"}
    )
    mock_client.set_weather_location.side_effect = IkeaObegransadLedConnectionError(
        "down"
    )
    mock_client.get_config.side_effect = IkeaObegransadLedConnectionError("down")

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert "Cannot set the weather location" in caplog.text
    assert hass.states.get(SENSOR_WEATHER).state == "unknown"


async def test_websocket_pushes_merge_into_the_state(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    push: Callable[[dict[str, Any]], None],
) -> None:
    # The info events of the WebSocket have no network details: the WiFi
    # sensor keeps its value instead of turning unknown.
    push({"event": "info", "plugin": 1, "brightness": 10, "data": [0] * 256})
    await hass.async_block_till_done()

    assert hass.states.get(SENSOR_PLUGIN).state == "Draw"
    assert hass.states.get(SENSOR_WIFI).state == "-58"
    assert hass.states.get(LIGHT).attributes["brightness"] == 10

    push({"event": "something-else", "plugin": 2})
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR_PLUGIN).state == "Draw"


async def test_entities_become_unavailable_when_polling_fails(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_client.get_info.side_effect = IkeaObegransadLedConnectionError("down")

    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE


async def test_migrates_version_1_entries(
    hass: HomeAssistant, mock_client: MagicMock, mock_websocket: MagicMock
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        unique_id=HOST,
        data={"Hostname or IP": f" {HOST} ", "Weather Location": "", "DDP": "DDP"},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.version == 2
    assert dict(entry.data) == {CONF_HOST: HOST, CONF_WEATHER_LOCATION: ""}
    assert entry.state is ConfigEntryState.LOADED


async def test_a_version_1_entry_without_host_is_not_migrated(
    hass: HomeAssistant, mock_client: MagicMock, mock_websocket: MagicMock
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=1, data={"DDP": "DDP"})
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_entries_of_a_newer_version_are_not_downgraded(
    hass: HomeAssistant, mock_client: MagicMock, mock_websocket: MagicMock
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=3, data={CONF_HOST: HOST})
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_current_entries_are_left_alone(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    data = dict(config_entry.data)

    assert await async_migrate_entry(hass, config_entry)

    assert (config_entry.version, dict(config_entry.data)) == (2, data)


async def test_newer_entries_are_not_migrated(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=3, data={CONF_HOST: HOST})

    assert not await async_migrate_entry(hass, entry)
