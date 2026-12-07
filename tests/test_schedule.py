"""The schedule switch, the scheduled brightness and the adaptive polling."""

from datetime import time, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import (
    DOMAIN as NUMBER_DOMAIN,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.time import (
    ATTR_TIME,
)
from homeassistant.components.time import (
    DOMAIN as TIME_DOMAIN,
)
from homeassistant.components.time import (
    SERVICE_SET_VALUE as SERVICE_SET_TIME,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.ikea_obegransad_led.const import (
    CONNECTED_SCAN_INTERVAL,
    SCAN_INTERVAL,
)

PREFIX = "ikea_obegransad_led_wall_light"
SCHEDULE = f"switch.{PREFIX}_schedule"
DIMMING = f"switch.{PREFIX}_scheduled_brightness"
LEVEL = f"number.{PREFIX}_scheduled_brightness_level"
START = f"time.{PREFIX}_scheduled_brightness_start"
END = f"time.{PREFIX}_scheduled_brightness_end"


async def _switch(hass: HomeAssistant, service: str, entity_id: str) -> None:
    await hass.services.async_call(
        SWITCH_DOMAIN, service, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )


@pytest.mark.usefixtures("init_integration")
async def test_schedule_switch(hass: HomeAssistant, mock_client: MagicMock) -> None:
    state = hass.states.get(SCHEDULE)
    assert state.state == STATE_OFF
    assert state.attributes["schedule_count"] == 1

    await _switch(hass, SERVICE_TURN_ON, SCHEDULE)
    mock_client.start_schedule.assert_awaited_once_with()
    assert hass.states.get(SCHEDULE).state == STATE_ON

    await _switch(hass, SERVICE_TURN_OFF, SCHEDULE)
    mock_client.stop_schedule.assert_awaited_once_with()
    assert hass.states.get(SCHEDULE).state == STATE_OFF


async def test_schedule_switch_without_a_schedule(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    info["schedule"] = []
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError):
        await _switch(hass, SERVICE_TURN_ON, SCHEDULE)
    # Nothing to stop: the lamp would answer 404.
    await _switch(hass, SERVICE_TURN_OFF, SCHEDULE)
    mock_client.start_schedule.assert_not_called()
    mock_client.stop_schedule.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_scheduled_brightness(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    mock_client.set_brightness_schedule.return_value = {
        "baseBrightness": 200,
        "brightness": 51,
        "brightnessSchedule": {
            "enabled": True,
            "startTime": "22:00",
            "endTime": "07:00",
            "brightness": 51,
            "active": True,
        },
    }
    assert hass.states.get(DIMMING).state == STATE_OFF
    assert hass.states.get(LEVEL).state == "8"  # 20/255
    assert hass.states.get(START).state == "22:00:00"
    assert hass.states.get(END).state == "07:00:00"

    await _switch(hass, SERVICE_TURN_ON, DIMMING)

    # The lamp needs the whole configuration: the rest is kept.
    mock_client.set_brightness_schedule.assert_awaited_once_with(
        {"enabled": True, "startTime": "22:00", "endTime": "07:00", "brightness": 20}
    )
    state = hass.states.get(DIMMING)
    assert state.state == STATE_ON
    assert state.attributes["active"] is True
    assert hass.states.get(f"light.{PREFIX}").attributes["base_brightness"] == 200

    await _switch(hass, SERVICE_TURN_OFF, DIMMING)
    assert mock_client.set_brightness_schedule.await_args.args[0]["enabled"] is False


@pytest.mark.usefixtures("init_integration")
async def test_scheduled_brightness_level_and_times(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    # An answer without the new state: what was sent is shown.
    mock_client.set_brightness_schedule.return_value = {"status": "ok"}

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: LEVEL, ATTR_VALUE: 50},
        blocking=True,
    )
    assert mock_client.set_brightness_schedule.await_args.args[0]["brightness"] == 128
    assert hass.states.get(LEVEL).state == "50"

    await hass.services.async_call(
        TIME_DOMAIN,
        SERVICE_SET_TIME,
        {ATTR_ENTITY_ID: START, ATTR_TIME: time(23, 30)},
        blocking=True,
    )
    assert mock_client.set_brightness_schedule.await_args.args[0]["startTime"] == (
        "23:30"
    )
    assert hass.states.get(START).state == "23:30:00"

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            TIME_DOMAIN,
            SERVICE_SET_TIME,
            {ATTR_ENTITY_ID: END, ATTR_TIME: time(23, 30)},
            blocking=True,
        )
    assert mock_client.set_brightness_schedule.await_count == 2


async def test_scheduled_brightness_with_odd_values(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    info["brightnessSchedule"] = {"enabled": True, "startTime": "late"}
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(START).state == STATE_UNKNOWN
    assert hass.states.get(LEVEL).state == STATE_UNKNOWN

    # Missing values get the defaults when the configuration is sent.
    await _switch(hass, SERVICE_TURN_OFF, DIMMING)
    mock_client.set_brightness_schedule.assert_awaited_once_with(
        {"enabled": False, "startTime": "late", "endTime": "07:00", "brightness": 20}
    )


async def test_firmware_without_scheduled_brightness(
    hass: HomeAssistant,
    info: dict[str, Any],
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    del info["brightnessSchedule"]
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(SCHEDULE) is not None
    for entity_id in (DIMMING, LEVEL, START, END):
        assert hass.states.get(entity_id) is None


async def test_polling_follows_the_websocket(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,  # before the setup: the clock stays put
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    coordinator = init_integration.runtime_data
    connection = mock_websocket.set_connection_listener.call_args.args[0]
    polls = mock_client.get_info.await_count

    # Connected: the lamp pushes its changes, polling slows down.
    connection(True)
    await hass.async_block_till_done()
    assert coordinator.update_interval == CONNECTED_SCAN_INTERVAL
    assert mock_client.get_info.await_count == polls  # first connection

    # Dropped: poll often again, and right now (is the lamp still there?).
    connection(False)
    await hass.async_block_till_done()
    assert coordinator.update_interval == SCAN_INTERVAL
    assert mock_client.get_info.await_count == polls + 1

    # Back: refresh what may have changed meanwhile (after the cooldown of
    # the refresh requests, 10 s).
    connection(True)
    await hass.async_block_till_done()
    assert coordinator.update_interval == CONNECTED_SCAN_INTERVAL
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert mock_client.get_info.await_count == polls + 2


async def test_the_device_shows_the_firmware_of_the_lamp(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    (device,) = dr.async_entries_for_config_entry(
        dr.async_get(hass), init_integration.entry_id
    )

    # The official build the lamp runs, not the version of the integration.
    assert (device.sw_version, device.hw_version) == ("1.0.1", "ESP32")
