"""Sensors, binary sensor, select, buttons, camera, notify and diagnostics."""

import io
from typing import Any
from unittest.mock import MagicMock

import pytest
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.components.camera import async_get_image
from homeassistant.components.notify import (
    ATTR_MESSAGE,
    ATTR_TITLE,
    SERVICE_SEND_MESSAGE,
)
from homeassistant.components.notify import (
    DOMAIN as NOTIFY_DOMAIN,
)
from homeassistant.components.select import (
    ATTR_OPTION,
    ATTR_OPTIONS,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.select import (
    DOMAIN as SELECT_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from PIL import Image
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedConnectionError,
)
from custom_components.ikea_obegransad_led.camera import render_display
from custom_components.ikea_obegransad_led.const import DOMAIN
from custom_components.ikea_obegransad_led.diagnostics import (
    async_get_config_entry_diagnostics,
)

PREFIX = "ikea_obegransad_led_wall_light"


def _state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "init_integration")
async def test_sensors(hass: HomeAssistant) -> None:
    assert _state(hass, f"sensor.{PREFIX}_rotation") == "90°"
    assert _state(hass, f"sensor.{PREFIX}_brightness") == "78"
    assert _state(hass, f"sensor.{PREFIX}_active_plugin") == "Clock"
    assert _state(hass, f"sensor.{PREFIX}_status") == "none"
    assert _state(hass, f"sensor.{PREFIX}_schedule_count") == "1"
    assert _state(hass, f"sensor.{PREFIX}_weather_location") == "Milan"
    assert _state(hass, f"sensor.{PREFIX}_wifi_signal") == "-58"
    assert _state(hass, f"sensor.{PREFIX}_uptime") == "3600"
    assert _state(hass, f"sensor.{PREFIX}_free_memory") == "123456"
    assert _state(hass, f"sensor.{PREFIX}_ip_address") == "192.168.1.50"
    assert _state(hass, f"sensor.{PREFIX}_mac_address") == "AA:BB:CC:DD:EE:FF"


@pytest.mark.parametrize(
    ("status", "expected"),
    [(2, "update"), ("LOADING", "loading"), (9, STATE_UNKNOWN), (None, STATE_UNKNOWN)],
)
async def test_status_sensor(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    status: Any,
    expected: str,
) -> None:
    info["status"] = status
    info["rotation"] = 7
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert _state(hass, f"sensor.{PREFIX}_status") == expected
    assert _state(hass, f"sensor.{PREFIX}_rotation") == STATE_UNKNOWN


@pytest.mark.usefixtures("init_integration")
async def test_unique_ids_and_device(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    # The unique ids of the existing installations must not change.
    entry_id = init_integration.entry_id
    unique_ids = {
        entity.unique_id.removeprefix(entry_id)
        for entity in er.async_entries_for_config_entry(entity_registry, entry_id)
    }
    assert unique_ids == {
        "",
        "_schedule_active",
        "_plugin_select",
        "_screen_camera",
        "_notify",
        "_firmware",
        "_schedule",
        "_scheduled_brightness",
        "_scheduled_brightness_level",
        "_scheduled_brightness_start",
        "_scheduled_brightness_end",
        *(
            f"_{key}"
            for key in (
                "rotation",
                "brightness",
                "active_plugin",
                "status",
                "schedule_count",
                "weather_location",
                "wifi_signal",
                "uptime",
                "free_memory",
                "ip_address",
                "mac_address",
                "chip",
                "rotate_right",
                "rotate_left",
                "persist_plugin",
                "clear_storage",
                "start_schedule",
                "stop_schedule",
                "clear_schedule",
            )
        ),
    }
    (device,) = dr.async_entries_for_config_entry(device_registry, entry_id)
    assert device.identifiers == {(DOMAIN, entry_id)}
    assert device.manufacturer == "IKEA"
    assert device.configuration_url == "http://ikea-led.lan"
    assert (dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff") in device.connections


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "init_integration")
async def test_schedule_binary_sensor(hass: HomeAssistant) -> None:
    state = hass.states.get(f"binary_sensor.{PREFIX}_schedule_active")

    assert state.state == STATE_OFF
    assert state.attributes["schedule_count"] == 1


@pytest.mark.usefixtures("init_integration")
async def test_plugin_select(hass: HomeAssistant, mock_client: MagicMock) -> None:
    entity_id = f"select.{PREFIX}_plugin"
    state = hass.states.get(entity_id)
    assert state.state == "Clock"
    assert state.attributes[ATTR_OPTIONS] == ["Draw", "Breakout", "Clock", "DDP"]

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: entity_id, ATTR_OPTION: "Breakout"},
        blocking=True,
    )
    mock_client.set_plugin.assert_awaited_once_with(2)


async def test_plugin_select_of_a_vanished_plugin(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_client: MagicMock
) -> None:
    entity = next(
        e
        for e in hass.data["entity_components"][SELECT_DOMAIN].entities
        if e.entity_id == f"select.{PREFIX}_plugin"
    )

    with pytest.raises(ServiceValidationError):
        await entity.async_select_option("Gone")
    mock_client.set_plugin.assert_not_called()


@pytest.mark.parametrize(
    ("button", "method", "args"),
    [
        ("rotate_right", "rotate_display", ("right",)),
        ("rotate_left", "rotate_display", ("left",)),
        ("persist_plugin", "persist_plugin", ()),
    ],
)
@pytest.mark.usefixtures("init_integration")
async def test_websocket_buttons(
    hass: HomeAssistant,
    mock_websocket: MagicMock,
    mock_client: MagicMock,
    button: str,
    method: str,
    args: tuple[str, ...],
) -> None:
    entity_id = f"button.{PREFIX}_{button}"

    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )
    getattr(mock_websocket, method).assert_awaited_once_with(*args)

    getattr(mock_websocket, method).return_value = False
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: entity_id}, blocking=True
        )


@pytest.mark.parametrize(
    "button", ["clear_storage", "start_schedule", "stop_schedule", "clear_schedule"]
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "init_integration")
async def test_rest_buttons(
    hass: HomeAssistant, mock_client: MagicMock, mock_websocket: MagicMock, button: str
) -> None:
    calls = mock_client.get_info.await_count

    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: f"button.{PREFIX}_{button}"},
        blocking=True,
    )

    getattr(mock_client, button).assert_awaited_once_with()
    # The lamp pushes its new state over the WebSocket: no extra request.
    assert mock_client.get_info.await_count == calls

    mock_websocket.connected = False
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: f"button.{PREFIX}_{button}"},
        blocking=True,
    )
    assert mock_client.get_info.await_count == calls + 1  # no push: polled


@pytest.mark.usefixtures("init_integration")
async def test_camera(hass: HomeAssistant, mock_client: MagicMock) -> None:
    image = await async_get_image(hass, f"camera.{PREFIX}_screen")

    assert image.content_type == "image/jpeg"
    picture = Image.open(io.BytesIO(image.content))
    assert picture.size == (256, 256)

    mock_client.get_display_data.side_effect = IkeaObegransadLedConnectionError("x")
    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, f"camera.{PREFIX}_screen")


@pytest.mark.usefixtures("init_integration")
async def test_camera_pads_short_display_data(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    mock_client.get_display_data.return_value = b"\xff" * 10

    image = await async_get_image(hass, f"camera.{PREFIX}_screen")

    picture = Image.open(io.BytesIO(image.content)).convert("L")
    assert picture.getpixel((0, 0)) > 200  # the first LEDs are lit
    assert picture.getpixel((255, 255)) < 50  # the missing ones are not


def test_render_display_scales_each_led() -> None:
    picture = Image.open(io.BytesIO(render_display(bytes(256))))

    assert picture.size == (256, 256)


@pytest.mark.usefixtures("init_integration")
async def test_notify(hass: HomeAssistant, mock_client: MagicMock) -> None:
    await hass.services.async_call(
        NOTIFY_DOMAIN,
        SERVICE_SEND_MESSAGE,
        {
            ATTR_ENTITY_ID: f"notify.{PREFIX}_message",
            ATTR_MESSAGE: "Door open",
            ATTR_TITLE: "Alarm",
        },
        blocking=True,
    )

    mock_client.set_plugin.assert_awaited_once_with(4)  # DDP, from the plugin list
    mock_client.set_plugin_by_name.assert_not_called()
    mock_client.send_message.assert_awaited_once_with(text="Alarm: Door open")


async def test_diagnostics_redact_the_network_details(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    diagnostics = await async_get_config_entry_diagnostics(hass, init_integration)

    assert diagnostics["entry"]["data"]["host"] == "**REDACTED**"
    assert diagnostics["info"]["macAddress"] == "**REDACTED**"
    assert diagnostics["info"]["ipAddress"] == "**REDACTED**"
    assert diagnostics["info"]["rssi"] == -58
    assert diagnostics["websocket_connected"] is True
