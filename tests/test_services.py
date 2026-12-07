"""Service actions: validation, the lamp they target, errors."""

from typing import Any
from unittest.mock import MagicMock

import pytest
import voluptuous as vol
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedConnectionError,
)
from custom_components.ikea_obegransad_led.const import DOMAIN


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(DOMAIN, service, data, blocking=True)


@pytest.mark.usefixtures("init_integration")
async def test_send_message(hass: HomeAssistant, mock_client: MagicMock) -> None:
    await _call(
        hass,
        "send_message",
        message="Hello",
        repeat=2,
        graph="1, 2,3,",
        miny=0,
        maxy="15",
        message_id="42",
    )

    mock_client.set_plugin_by_name.assert_awaited_once_with("DDP")
    mock_client.send_message.assert_awaited_once_with(
        text="Hello",
        repeat=2,
        delay=70,
        graph=[1, 2, 3],
        miny=0,
        maxy=15,
        message_id=42,
    )


@pytest.mark.usefixtures("init_integration")
async def test_send_a_graph_as_a_list(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    await _call(hass, "send_message", graph=[4, "5"])

    assert mock_client.send_message.await_args.kwargs["graph"] == [4, 5]
    assert mock_client.send_message.await_args.kwargs["text"] == ""


@pytest.mark.parametrize("graph", ["1,x", 7, {"a": 1}])
@pytest.mark.usefixtures("init_integration")
async def test_invalid_graphs(hass: HomeAssistant, graph: Any) -> None:
    with pytest.raises(vol.Invalid):
        await _call(hass, "send_message", message="x", graph=graph)


@pytest.mark.usefixtures("init_integration")
async def test_an_empty_message_is_refused(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    with pytest.raises(ServiceValidationError):
        await _call(hass, "send_message")
    mock_client.send_message.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_text_message_ids_are_sent_with_a_warning(
    hass: HomeAssistant, mock_client: MagicMock, caplog: pytest.LogCaptureFixture
) -> None:
    await _call(hass, "send_message", message="x", message_id="temp_graph")

    assert mock_client.send_message.await_args.kwargs["message_id"] == "temp_graph"
    assert "is not a number" in caplog.text


@pytest.mark.usefixtures("init_integration")
async def test_remove_message(hass: HomeAssistant, mock_client: MagicMock) -> None:
    await _call(hass, "remove_message", message_id=7)

    mock_client.remove_message.assert_awaited_once_with(7)


@pytest.mark.parametrize(
    "schedule",
    ['[{"pluginId": 2, "duration": 60}]', [{"pluginId": 2, "duration": 60}]],
)
@pytest.mark.usefixtures("init_integration")
async def test_set_schedule(
    hass: HomeAssistant, mock_client: MagicMock, schedule: Any
) -> None:
    await _call(hass, "set_schedule", schedule=schedule)

    mock_client.set_schedule.assert_awaited_once_with('[{"pluginId":2,"duration":60}]')


@pytest.mark.parametrize("schedule", ["[{", '{"pluginId": 2}'])
@pytest.mark.usefixtures("init_integration")
async def test_invalid_schedules(hass: HomeAssistant, schedule: str) -> None:
    with pytest.raises(vol.Invalid):
        await _call(hass, "set_schedule", schedule=schedule)


@pytest.mark.parametrize(
    ("service", "method"),
    [
        ("start_schedule", "start_schedule"),
        ("stop_schedule", "stop_schedule"),
        ("clear_schedule", "clear_schedule"),
        ("clear_storage", "clear_storage"),
    ],
)
@pytest.mark.usefixtures("init_integration")
async def test_rest_commands(
    hass: HomeAssistant, mock_client: MagicMock, service: str, method: str
) -> None:
    await _call(hass, service)

    getattr(mock_client, method).assert_awaited_once_with()


@pytest.mark.usefixtures("init_integration")
async def test_websocket_commands(
    hass: HomeAssistant, mock_websocket: MagicMock
) -> None:
    await _call(hass, "rotate_display", direction="left")
    await _call(hass, "rotate_display")
    await _call(hass, "persist_plugin")

    assert [c.args for c in mock_websocket.rotate_display.await_args_list] == [
        ("left",),
        ("right",),
    ]
    mock_websocket.persist_plugin.assert_awaited_once_with()

    mock_websocket.persist_plugin.return_value = False
    with pytest.raises(HomeAssistantError):
        await _call(hass, "persist_plugin")


@pytest.mark.usefixtures("init_integration")
async def test_get_display_data_returns_the_pixels(hass: HomeAssistant) -> None:
    response = await hass.services.async_call(
        DOMAIN, "get_display_data", {}, blocking=True, return_response=True
    )

    assert response == {"data": list(range(256))}


@pytest.mark.usefixtures("init_integration")
async def test_errors_of_the_lamp(hass: HomeAssistant, mock_client: MagicMock) -> None:
    mock_client.start_schedule.side_effect = IkeaObegransadLedConnectionError("down")

    with pytest.raises(HomeAssistantError) as raised:
        await _call(hass, "start_schedule")

    assert not isinstance(raised.value, ServiceValidationError)


async def test_target_lamp(
    hass: HomeAssistant, init_integration: MockConfigEntry, mock_client: MagicMock
) -> None:
    other = MockConfigEntry(
        domain=DOMAIN, version=2, unique_id="other.lan", data={CONF_HOST: "other.lan"}
    )
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    await hass.async_block_till_done()

    # Two lamps: the action must name one.
    with pytest.raises(ServiceValidationError):
        await _call(hass, "start_schedule")
    await _call(hass, "start_schedule", config_entry_id=other.entry_id)
    mock_client.start_schedule.assert_awaited_once_with()
    with pytest.raises(ServiceValidationError):
        await _call(hass, "start_schedule", config_entry_id="unknown")


async def test_no_loaded_lamp(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_unload(init_integration.entry_id)

    with pytest.raises(ServiceValidationError):
        await _call(hass, "start_schedule")
