"""Setup, unload and migration of config entries; the coordinator."""

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.ikea_obegransad_led import async_migrate_entry
from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedConnectionError,
)
from custom_components.ikea_obegransad_led.const import (
    CONF_BOARD,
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


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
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


SENSOR_CHIP = "sensor.ikea_obegransad_led_wall_light_chip"


def _device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return device


async def test_the_chip_of_an_official_build(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    state = hass.states.get(SENSOR_CHIP)

    assert state.state == "ESP32"
    assert state.attributes["board"] == "esp32dev"
    assert state.attributes["board_source"] == "firmware"
    assert state.attributes["firmware_version"] == "1.0.1"
    assert _device(hass, init_integration).hw_version == "ESP32"


async def test_the_chip_of_a_board_chosen_in_the_options(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    ota_metadata: dict[str, Any],
) -> None:
    ota_metadata["fwu"] = 1234  # not an official build
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR_CHIP).state == "ESP32"

    hass.config_entries.async_update_entry(
        config_entry, options={CONF_BOARD: "esp32s3"}
    )
    await hass.async_block_till_done()

    assert hass.states.get(SENSOR_CHIP).state == "ESP32-S3"
    assert hass.states.get(SENSOR_CHIP).attributes["board_source"] == "options"
    assert _device(hass, config_entry).hw_version == "ESP32-S3"


async def test_no_chip_without_ota_metadata(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    push: Callable[[dict[str, Any]], None],
) -> None:
    mock_client.get_ota_metadata.return_value = None
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    push({"event": "info", "plugin": 1})
    await hass.async_block_till_done()

    assert hass.states.get(SENSOR_CHIP).state == "unknown"
    assert _device(hass, config_entry).hw_version is None


async def test_ota_metadata_is_read_again_after_a_restart(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    info: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_client.get_ota_metadata.side_effect = IkeaObegransadLedConnectionError("x")
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_client.get_ota_metadata.await_count == 1

    async def poll() -> None:
        freezer.tick(SCAN_INTERVAL)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    # It failed: asked again at the next poll.
    mock_client.get_ota_metadata.side_effect = None
    await poll()
    assert mock_client.get_ota_metadata.await_count == 2
    await poll()
    assert mock_client.get_ota_metadata.await_count == 2  # read once
    # The uptime went back: the lamp restarted (e.g. updated by hand).
    mock_client.get_info.return_value = {**info, "uptime": 5}
    await poll()
    assert mock_client.get_ota_metadata.await_count == 3


async def test_messages_switch_to_the_message_plugin_only_when_needed(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    info["plugin"] = 4  # DDP is active
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data

    assert await coordinator.async_activate_plugin("ddp")
    mock_client.set_plugin.assert_not_called()

    # Without the WebSocket the active plugin may be stale: set it anyway.
    mock_websocket.connected = False
    assert await coordinator.async_activate_plugin("DDP")
    mock_client.set_plugin.assert_awaited_once_with(4)

    # A plugin the list does not know (yet): asked to the lamp by name.
    mock_client.set_plugin_by_name.return_value = False
    assert not await coordinator.async_activate_plugin("Newer")
    mock_client.set_plugin_by_name.assert_awaited_once_with("Newer")


async def test_display_data_of_info_events(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    push: Callable[[dict[str, Any]], None],
) -> None:
    coordinator = init_integration.runtime_data
    frames: list[bytes] = []
    unsubscribe = coordinator.async_subscribe_frames(frames.append)

    push({"event": "info", "data": [0] * 255 + [9]})
    push({"event": "info", "data": [300] * 256})  # not bytes: ignored
    push({"event": "info", "data": [1, 2]})  # not a display: ignored

    assert frames == [bytes([0] * 255 + [9])]
    assert coordinator.frame == bytes([0] * 255 + [9])
    unsubscribe()
    await hass.async_block_till_done()


async def test_the_live_preview_follows_its_viewers(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_websocket: MagicMock
) -> None:
    coordinator = init_integration.runtime_data

    first = coordinator.async_subscribe_frames(lambda frame: None)
    second = coordinator.async_subscribe_frames(lambda frame: None)
    await hass.async_block_till_done()
    first()  # someone still watches
    await hass.async_block_till_done()
    assert [c.kwargs for c in mock_websocket.set_live_preview.await_args_list] == [
        {"enabled": True}
    ]

    second()
    await hass.async_block_till_done()
    assert mock_websocket.set_live_preview.await_args_list[-1].kwargs == {
        "enabled": False
    }
