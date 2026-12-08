"""WebSocket API of the dashboard card: the lamp, its live state, drawing.

The card never talks to the lamp itself (a browser on an HTTPS page, or away
from home, cannot reach it): Home Assistant relays the state and the frames
of the display, and sends the drawing commands.
"""

import base64
from collections.abc import Callable
from typing import Any

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .websocket import FRAME_SIZE

#: At most 20 frames per second to a dashboard (the newest one wins).
FRAME_INTERVAL = 0.05
#: Plugin options of the card and the WebSocket event the firmware reads:
#: option -> (event, field, minimum, maximum).
PLUGIN_OPTIONS = {
    "game_of_life_delay": ("goldelay", "delay", 1, 4000),
    "artnet_universe": ("artnet", "universe", 0, 255),
}
DRAW_ACTIONS = ("pixel", "screen", "clear", "persist", "load")
#: The lamp exists but cannot be reached now: try again later.
ERR_UNAVAILABLE = "unavailable"
#: Entry states of a lamp that Home Assistant is still trying to reach.
RETRYING = (
    ConfigEntryState.NOT_LOADED,
    ConfigEntryState.SETUP_IN_PROGRESS,
    ConfigEntryState.SETUP_RETRY,
)
BYTE = vol.All(vol.Coerce(int), vol.Range(min=0, max=255))


@callback
def async_register_websocket_api(hass: HomeAssistant) -> None:
    """Register the commands of the card."""
    websocket_api.async_register_command(hass, ws_lamp)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_draw)
    websocket_api.async_register_command(hass, ws_plugin_option)


def _loaded_entry(
    hass: HomeAssistant, entry_id: str
) -> IkeaObegransadLedConfigEntry | None:
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        return None
    if entry.state is not ConfigEntryState.LOADED:
        return None
    return entry


def _check_light(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    entry_id: str,
    permission: str,
) -> None:
    """The user must have ``permission`` on the light of the lamp."""
    light = er.async_get(hass).async_get_entity_id("light", DOMAIN, entry_id)
    if light is None or not connection.user.permissions.check_entity(light, permission):
        raise Unauthorized(entity_id=light, permission=permission)


def _coordinator(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    *,
    control: bool = False,
) -> IkeaObegransadLedDataUpdateCoordinator | None:
    """The lamp of ``msg["entry_id"]`` (an error is sent when there is none).

    The user must be allowed to read the light of the lamp or, with
    ``control``, to control it.
    """
    entry = _loaded_entry(hass, msg["entry_id"])
    if entry is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "The lamp is not loaded"
        )
        return None
    _check_light(
        hass, connection, entry.entry_id, POLICY_CONTROL if control else POLICY_READ
    )
    return entry.runtime_data


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/lamp",
        vol.Required("entity_id"): str,
    }
)
@callback
def ws_lamp(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The lamp of an entity: its entry, its entities by key, its state.

    Users who can read its light get it (the card needs no more: not the
    address of the lamp, for instance). A lamp Home Assistant cannot reach
    yet gives ``unavailable``: the card tries again.
    """
    registry = er.async_get(hass)
    entity = registry.async_get(msg["entity_id"])
    entry = (
        hass.config_entries.async_get_entry(entity.config_entry_id)
        if entity is not None
        and entity.platform == DOMAIN
        and entity.config_entry_id is not None
        else None
    )
    if entry is not None and entry.disabled_by is None and entry.state in RETRYING:
        if not connection.user.permissions.check_entity(msg["entity_id"], POLICY_READ):
            raise Unauthorized(entity_id=msg["entity_id"], permission=POLICY_READ)
        connection.send_error(
            msg["id"],
            ERR_UNAVAILABLE,
            f"The lamp of {msg['entity_id']} cannot be reached yet: Home "
            "Assistant keeps trying",
        )
        return
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_FOUND,
            f"{msg['entity_id']} is not an entity of a loaded lamp",
        )
        return
    _check_light(hass, connection, entry.entry_id, POLICY_READ)
    entities = {}
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.disabled_by is not None:
            continue
        key = item.unique_id.removeprefix(f"{entry.entry_id}_")
        entities["light" if key == entry.entry_id else key] = item.entity_id
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "entities": entities,
            "state": entry.runtime_data.card_state,
        },
    )


class FrameForwarder:
    """Send frames at most every FRAME_INTERVAL; the newest one wins."""

    def __init__(self, hass: HomeAssistant, send: Callable[[bytes], None]) -> None:
        """Forward frames to ``send``."""
        self._hass = hass
        self._send = send
        self._pending: bytes | None = None
        self._timer: CALLBACK_TYPE | None = None

    @callback
    def async_frame(self, frame: bytes) -> None:
        """A new frame: sent now, or when the interval is over."""
        if self._timer is not None:
            self._pending = frame
            return
        self._send(frame)
        self._timer = async_call_later(self._hass, FRAME_INTERVAL, self._release)

    @callback
    def _release(self, _now: Any) -> None:
        self._timer = None
        if (frame := self._pending) is not None:
            self._pending = None
            self.async_frame(frame)

    @callback
    def async_cancel(self) -> None:
        """Stop forwarding."""
        if self._timer is not None:
            self._timer()
            self._timer = None
        self._pending = None


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/subscribe",
        vol.Required("entry_id"): str,
    }
)
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the state of the lamp on every change, and the live frames.

    Events: ``{"state": {...}}``, ``{"frame": "<base64, 256 bytes>"}`` and
    ``{"closed": true}`` when the lamp is unloaded (subscribe again once it
    is loaded).
    """
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    msg_id = msg["id"]

    @callback
    def send_state() -> None:
        connection.send_message(
            websocket_api.event_message(msg_id, {"state": coordinator.card_state})
        )

    def send_frame(frame: bytes) -> None:
        connection.send_message(
            websocket_api.event_message(
                msg_id, {"frame": base64.b64encode(frame).decode("ascii")}
            )
        )

    forwarder = FrameForwarder(hass, send_frame)
    unsubscribers = [
        coordinator.async_add_listener(send_state),
        coordinator.async_subscribe_frames(forwarder.async_frame),
    ]

    @callback
    def unsubscribe() -> None:
        while unsubscribers:
            unsubscribers.pop()()
        forwarder.async_cancel()

    @callback
    def lamp_unloaded() -> None:
        if connection.subscriptions.pop(msg_id, None) is not None:
            unsubscribe()
            connection.send_message(
                websocket_api.event_message(msg_id, {"closed": True})
            )

    connection.subscriptions[msg_id] = unsubscribe
    coordinator.config_entry.async_on_unload(lamp_unloaded)
    connection.send_result(msg_id)
    send_state()
    if coordinator.frame is not None:
        forwarder.async_frame(coordinator.frame)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/draw",
        vol.Required("entry_id"): str,
        vol.Required("action"): vol.In(DRAW_ACTIONS),
        vol.Optional("index"): BYTE,
        vol.Optional("value"): BYTE,
        vol.Optional("data"): vol.All(
            [BYTE], vol.Length(min=FRAME_SIZE, max=FRAME_SIZE)
        ),
    }
)
@websocket_api.async_response
async def ws_draw(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Draw with the Draw plugin: a pixel, a whole screen, clear, save, load.

    ``pixel`` needs ``index`` (0-255, the LED of the firmware's buffer) and
    ``value`` (brightness); ``screen`` needs ``data`` (256 values).
    """
    coordinator = _coordinator(hass, connection, msg, control=True)
    if coordinator is None:
        return
    action = msg["action"]
    fields: dict[str, Any] = {}
    if action == "pixel":
        if "index" not in msg or "value" not in msg:
            connection.send_error(
                msg["id"],
                websocket_api.ERR_INVALID_FORMAT,
                "A pixel needs an index and a value",
            )
            return
        event = "led"
        fields = {"index": msg["index"], "status": msg["value"]}
    elif action == "screen":
        if "data" not in msg:
            connection.send_error(
                msg["id"], websocket_api.ERR_INVALID_FORMAT, "A screen needs data"
            )
            return
        event = "screen"
        fields = {"data": msg["data"]}
    else:
        event = action
    await _send_event(coordinator, connection, msg["id"], event, fields)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/plugin_option",
        vol.Required("entry_id"): str,
        vol.Required("option"): vol.In(list(PLUGIN_OPTIONS)),
        vol.Required("value"): vol.Coerce(int),
    }
)
@websocket_api.async_response
async def ws_plugin_option(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set an option of a plugin (Game of Life speed, ArtNet universe)."""
    coordinator = _coordinator(hass, connection, msg, control=True)
    if coordinator is None:
        return
    event, field, minimum, maximum = PLUGIN_OPTIONS[msg["option"]]
    if not minimum <= msg["value"] <= maximum:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_INVALID_FORMAT,
            f"{msg['option']} goes from {minimum} to {maximum}",
        )
        return
    await _send_event(coordinator, connection, msg["id"], event, {field: msg["value"]})


async def _send_event(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    connection: websocket_api.ActiveConnection,
    msg_id: int,
    event: str,
    fields: dict[str, Any],
) -> None:
    if await coordinator.websocket.send_event(event, **fields):
        connection.send_result(msg_id)
    else:
        connection.send_error(
            msg_id,
            ERR_UNAVAILABLE,
            f"The WebSocket of the lamp at {coordinator.client.host} is not "
            "connected: try again in a few seconds",
        )
