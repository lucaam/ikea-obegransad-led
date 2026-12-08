"""The WebSocket API of the dashboard card, and the card's registration."""

import base64
import hashlib
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedConnectionError,
)
from custom_components.ikea_obegransad_led.card import (
    CARD_URL,
    async_register_card,
)
from custom_components.ikea_obegransad_led.const import DOMAIN
from custom_components.ikea_obegransad_led.ws_api import (
    FRAME_INTERVAL,
    FrameForwarder,
)

LIGHT = "light.ikea_obegransad_led_wall_light"
CARD_MODULE = "custom_components.ikea_obegransad_led.card"


async def _ws(hass: HomeAssistant, hass_ws_client: WebSocketGenerator, **kwargs: Any):
    client = await hass_ws_client(hass, **kwargs)

    async def call(**msg: Any) -> dict[str, Any]:
        await client.send_json_auto_id(msg)
        return await client.receive_json()

    return client, call


async def test_lamp(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(type="ikea_obegransad_led/lamp", entity_id=LIGHT)

    assert answer["success"], answer
    lamp = answer["result"]
    assert lamp["entry_id"] == init_integration.entry_id
    assert "host" not in lamp  # not for every user: the card does not need it
    assert lamp["entities"]["light"] == LIGHT
    assert lamp["entities"]["plugin_select"].startswith("select.")
    assert lamp["entities"]["scheduled_brightness"].startswith("switch.")
    # Disabled entities are left out.
    assert "schedule_active" not in lamp["entities"]
    state = lamp["state"]
    assert state["plugin"] == 3
    assert {"id": 4, "name": "DDP"} in state["plugins"]
    assert state["brightness_schedule"]["startTime"] == "22:00"


@pytest.mark.parametrize("entity_id", ["light.nope", "sun.sun"])
async def test_lamp_of_another_entity(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    entity_id: str,
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(type="ikea_obegransad_led/lamp", entity_id=entity_id)

    assert answer["error"]["code"] == "not_found"


async def test_subscribe(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_websocket: MagicMock,
    push: Any,
) -> None:
    coordinator = init_integration.runtime_data
    # The info events carry the display: the first frame comes from there.
    push({"event": "info", "data": [1] * 256})
    client, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/subscribe", entry_id=init_integration.entry_id
    )
    assert answer["success"]
    state = await client.receive_json()
    assert state["event"]["state"]["plugin"] == 3
    first = await client.receive_json()
    assert base64.b64decode(first["event"]["frame"]) == bytes([1] * 256)
    await hass.async_block_till_done()
    mock_websocket.set_live_preview.assert_awaited_once_with(enabled=True)

    # A burst of frames: the newest one follows after the interval.
    coordinator.async_handle_frame(bytes([2] * 256))
    coordinator.async_handle_frame(bytes([3] * 256))
    freezer.tick(FRAME_INTERVAL * 2)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    later = await client.receive_json()
    assert base64.b64decode(later["event"]["frame"]) == bytes([3] * 256)

    # A change of the lamp: a new state.
    push({"event": "info", "plugin": 1})
    pushed = await client.receive_json()
    assert pushed["event"]["state"]["plugin"] == 1

    await client.send_json_auto_id(
        {"type": "unsubscribe_events", "subscription": answer["id"]}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    mock_websocket.set_live_preview.assert_awaited_with(enabled=False)


async def test_subscription_ends_with_the_lamp(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    client, call = await _ws(hass, hass_ws_client)
    answer = await call(
        type="ikea_obegransad_led/subscribe", entry_id=init_integration.entry_id
    )
    assert answer["success"]
    await client.receive_json()  # the state

    assert await hass.config_entries.async_unload(init_integration.entry_id)

    assert (await client.receive_json())["event"] == {"closed": True}


async def test_unknown_lamp(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    for msg in (
        {"type": "ikea_obegransad_led/subscribe", "entry_id": "nope"},
        {"type": "ikea_obegransad_led/draw", "entry_id": "nope", "action": "clear"},
    ):
        assert (await call(**msg))["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("msg", "event", "fields"),
    [
        (
            {"action": "pixel", "index": 17, "value": 255},
            "led",
            {"index": 17, "status": 255},
        ),
        ({"action": "screen", "data": [1] * 256}, "screen", {"data": [1] * 256}),
        ({"action": "clear"}, "clear", {}),
        ({"action": "persist"}, "persist", {}),
        ({"action": "load"}, "load", {}),
    ],
)
async def test_draw(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_websocket: MagicMock,
    msg: dict[str, Any],
    event: str,
    fields: dict[str, Any],
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/draw", entry_id=init_integration.entry_id, **msg
    )

    assert answer["success"], answer
    mock_websocket.send_event.assert_awaited_once_with(event, **fields)


@pytest.mark.parametrize(
    "msg",
    [
        {"action": "pixel", "index": 17},
        {"action": "pixel", "value": 255},
        {"action": "screen"},
    ],
)
async def test_draw_needs_its_fields(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_websocket: MagicMock,
    msg: dict[str, Any],
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/draw", entry_id=init_integration.entry_id, **msg
    )

    assert answer["error"]["code"] == "invalid_format"
    mock_websocket.send_event.assert_not_called()


async def test_draw_without_websocket(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_websocket: MagicMock,
) -> None:
    mock_websocket.send_event.return_value = False
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/draw",
        entry_id=init_integration.entry_id,
        action="clear",
    )

    assert answer["error"]["code"] == "unavailable"


@pytest.mark.parametrize("command", ["lamp", "subscribe"])
async def test_users_who_cannot_read_the_light(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    command: str,
) -> None:
    _, call = await _ws(hass, hass_ws_client)
    readable = PolicyPermissions.check_entity
    msg = (
        {"entity_id": LIGHT}
        if command == "lamp"
        else {"entry_id": init_integration.entry_id}
    )

    def check_entity(self: PolicyPermissions, entity_id: str, key: str) -> bool:
        return entity_id != LIGHT and readable(self, entity_id, key)

    with patch.object(PolicyPermissions, "check_entity", check_entity):
        answer = await call(type=f"ikea_obegransad_led/{command}", **msg)

    assert answer["error"]["code"] == "unauthorized"


async def test_read_only_users_cannot_draw(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
    mock_websocket: MagicMock,
) -> None:
    _, call = await _ws(hass, hass_ws_client, access_token=hass_read_only_access_token)

    answer = await call(
        type="ikea_obegransad_led/draw",
        entry_id=init_integration.entry_id,
        action="clear",
    )

    assert answer["error"]["code"] == "unauthorized"
    mock_websocket.send_event.assert_not_called()


@pytest.mark.parametrize(
    ("option", "value", "event", "fields"),
    [
        ("game_of_life_delay", 500, "goldelay", {"delay": 500}),
        ("artnet_universe", 3, "artnet", {"universe": 3}),
    ],
)
async def test_plugin_options(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_websocket: MagicMock,
    option: str,
    value: int,
    event: str,
    fields: dict[str, Any],
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/plugin_option",
        entry_id=init_integration.entry_id,
        option=option,
        value=value,
    )

    assert answer["success"], answer
    mock_websocket.send_event.assert_awaited_once_with(event, **fields)


async def test_plugin_option_range(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_websocket: MagicMock,
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/plugin_option",
        entry_id=init_integration.entry_id,
        option="game_of_life_delay",
        value=0,
    )

    assert answer["error"]["code"] == "invalid_format"
    mock_websocket.send_event.assert_not_called()


async def test_plugin_option_of_an_unknown_lamp(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/plugin_option",
        entry_id="nope",
        option="artnet_universe",
        value=1,
    )

    assert answer["error"]["code"] == "not_found"


async def test_the_card_is_added_to_the_dashboards(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    hass.config.components.add("frontend")
    card = tmp_path / "ikea-obegransad-card.js"
    card.write_text("customElements;")
    http = MagicMock()
    http.async_register_static_paths = AsyncMock()
    with (
        patch.object(hass, "http", http),
        patch(f"{CARD_MODULE}.CARD_FILE", card),
        patch("homeassistant.components.frontend.add_extra_js_url") as add_extra_js_url,
    ):
        await async_register_card(hass)

    (config,) = http.async_register_static_paths.await_args.args[0]
    assert config.url_path == CARD_URL
    assert config.path == str(card)
    # The hash of the file: browsers load a new card after an update.
    url = add_extra_js_url.call_args.args[1]
    assert url == f"{CARD_URL}?v={hashlib.sha256(b'customElements;').hexdigest()[:12]}"


async def test_no_card_without_its_file(
    hass: HomeAssistant, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    hass.config.components.add("frontend")
    http = MagicMock()
    http.async_register_static_paths = AsyncMock()
    with (
        patch.object(hass, "http", http),
        patch(f"{CARD_MODULE}.CARD_FILE", tmp_path / "missing.js"),
    ):
        await async_register_card(hass)

    http.async_register_static_paths.assert_not_called()
    assert "npm run card:build" in caplog.text


async def test_no_card_without_frontend(hass: HomeAssistant) -> None:
    http = MagicMock()
    http.async_register_static_paths = AsyncMock()
    with patch.object(hass, "http", http):
        await async_register_card(hass)

    http.async_register_static_paths.assert_not_called()


async def test_a_lamp_that_is_not_loaded(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    # Set up http and websocket_api without loading the lamp.
    assert await async_setup_component(hass, "websocket_api", {})
    from custom_components.ikea_obegransad_led.ws_api import (  # noqa: PLC0415
        async_register_websocket_api,
    )

    async_register_websocket_api(hass)
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(
        type="ikea_obegransad_led/subscribe", entry_id=config_entry.entry_id
    )

    assert answer["error"]["code"] == "not_found"


async def _unreachable_lamp(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_client: MagicMock
) -> str:
    """A lamp known from earlier runs that cannot be reached now: its light."""
    light = (
        er.async_get(hass)
        .async_get_or_create(
            "light", DOMAIN, config_entry.entry_id, config_entry=config_entry
        )
        .entity_id
    )
    mock_client.get_info.side_effect = IkeaObegransadLedConnectionError("down")
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    return light


@pytest.mark.usefixtures("mock_websocket")
async def test_a_lamp_that_cannot_be_reached(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_client: MagicMock,
) -> None:
    light = await _unreachable_lamp(hass, config_entry, mock_client)
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(type="ikea_obegransad_led/lamp", entity_id=light)

    # The card says so and tries again.
    assert answer["error"]["code"] == "unavailable"


@pytest.mark.usefixtures("mock_websocket")
async def test_users_who_cannot_read_an_unreachable_lamp(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_client: MagicMock,
) -> None:
    light = await _unreachable_lamp(hass, config_entry, mock_client)
    _, call = await _ws(hass, hass_ws_client)

    with patch.object(PolicyPermissions, "check_entity", return_value=False):
        answer = await call(type="ikea_obegransad_led/lamp", entity_id=light)

    assert answer["error"]["code"] == "unauthorized"


@pytest.mark.usefixtures("mock_websocket")
async def test_a_disabled_lamp_is_not_found(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_client: MagicMock,
) -> None:
    light = await _unreachable_lamp(hass, config_entry, mock_client)
    assert await hass.config_entries.async_set_disabled_by(
        config_entry.entry_id, ConfigEntryDisabler.USER
    )
    _, call = await _ws(hass, hass_ws_client)

    answer = await call(type="ikea_obegransad_led/lamp", entity_id=light)

    # Home Assistant is not trying: nothing to wait for.
    assert answer["error"]["code"] == "not_found"


async def test_a_single_frame_is_sent_once(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[bytes] = []
    forwarder = FrameForwarder(hass, sent.append)

    forwarder.async_frame(b"a")
    # The interval is over with nothing waiting: nothing more is sent.
    freezer.tick(FRAME_INTERVAL * 2)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    forwarder.async_frame(b"b")
    forwarder.async_cancel()

    assert sent == [b"a", b"b"]
