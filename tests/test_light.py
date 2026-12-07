"""The light: state, on/off with and without the power switch, effects."""

from typing import Any
from unittest.mock import MagicMock, call

import pytest
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_EFFECT_LIST,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.components.light import (
    DOMAIN as LIGHT_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ikea_obegransad_led.api import IkeaObegransadLedResponseError
from custom_components.ikea_obegransad_led.const import DEFAULT_EFFECTS

LIGHT = "light.ikea_obegransad_led_wall_light"


async def _call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(
        LIGHT_DOMAIN, service, {ATTR_ENTITY_ID: LIGHT, **data}, blocking=True
    )


async def test_state(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    state = hass.states.get(LIGHT)

    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 200
    assert state.attributes[ATTR_EFFECT] == "Clock"
    assert state.attributes[ATTR_EFFECT_LIST] == ["Draw", "Breakout", "Clock", "DDP"]
    assert state.attributes["rotation"] == 1
    assert state.attributes["status"] == "NONE"
    assert state.attributes["schedule"] == [{"pluginId": 2, "duration": 60}]
    # The unique id of every version: the entry id.
    assert entity_registry.async_get(LIGHT).unique_id == init_integration.entry_id


@pytest.mark.usefixtures("init_integration")
async def test_turn_on_with_brightness_and_effect(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    await _call(hass, SERVICE_TURN_ON, **{ATTR_BRIGHTNESS: 80, ATTR_EFFECT: "Draw"})

    mock_client.set_plugin.assert_awaited_once_with(1)
    mock_client.set_brightness.assert_awaited_once_with(80)
    mock_client.set_power.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_unknown_effect(hass: HomeAssistant, mock_client: MagicMock) -> None:
    with pytest.raises(ServiceValidationError):
        await _call(hass, SERVICE_TURN_ON, **{ATTR_EFFECT: "Nope"})

    mock_client.set_plugin.assert_not_called()


async def test_power_switch_of_current_firmware(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    info["power"] = False
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    # Powered off, whatever the brightness.
    assert hass.states.get(LIGHT).state == STATE_OFF

    await _call(hass, SERVICE_TURN_ON)
    mock_client.set_power.assert_awaited_once_with(on=True)
    mock_client.set_brightness.assert_not_called()

    info["power"] = True
    await _call(hass, SERVICE_TURN_OFF)
    assert mock_client.set_power.await_args_list[-1] == call(on=False)
    mock_client.set_brightness.assert_not_called()


async def test_brightness_of_firmware_without_power_switch(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    del info["power"]
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    await _call(hass, SERVICE_TURN_OFF)
    mock_client.set_brightness.assert_awaited_once_with(0)

    # Turned on without a brightness: the last one comes back.
    info["brightness"] = 0
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF
    mock_client.set_brightness.reset_mock()
    await _call(hass, SERVICE_TURN_ON)
    mock_client.set_brightness.assert_awaited_once_with(255)
    mock_client.set_power.assert_not_called()


async def test_turn_on_restores_the_last_brightness(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    push: Any,
) -> None:
    push({"event": "info", "brightness": 0})
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF

    await _call(hass, SERVICE_TURN_ON)

    mock_client.set_brightness.assert_awaited_once_with(200)


async def test_effect_list_before_the_lamp_reports_plugins(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    del info["plugins"]
    info["status"] = "UPDATE"
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(LIGHT)
    assert state.attributes[ATTR_EFFECT_LIST] == DEFAULT_EFFECTS
    assert state.attributes.get(ATTR_EFFECT) is None
    assert state.attributes["status"] == "UPDATE"


@pytest.mark.usefixtures("init_integration")
async def test_errors_of_the_lamp(hass: HomeAssistant, mock_client: MagicMock) -> None:
    mock_client.set_power.side_effect = IkeaObegransadLedResponseError("422")

    with pytest.raises(HomeAssistantError, match="422"):
        await _call(hass, SERVICE_TURN_OFF)
