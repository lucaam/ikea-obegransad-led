"""WebSocket client of the ikea-led-obegraensad firmware (ws://<host>/ws).

The lamp pushes an ``info`` event on every change (plugin, brightness,
rotation, schedule...), and takes commands the REST API does not have
(rotate, persist-plugin).
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT = 10
HEARTBEAT = 30
MAX_BACKOFF = 300

type MessageListener = Callable[[dict[str, Any]], None]
type ConnectionListener = Callable[[bool], None]


class IkeaObegransadWebSocket:
    """A WebSocket connection to the lamp that reconnects by itself."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        """Store the session and the host of the lamp."""
        self.session = session
        self.host = host
        self.ws_url = f"ws://{host}/ws"
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._closing = False
        self._listener: MessageListener | None = None
        self._connection_listener: ConnectionListener | None = None
        # Logged once per outage, not on every reconnection attempt.
        self._unreachable_logged = False

    def set_listener(self, listener: MessageListener | None) -> None:
        """Call ``listener`` with every JSON object the lamp sends."""
        self._listener = listener

    def set_connection_listener(self, listener: ConnectionListener | None) -> None:
        """Call ``listener(True)`` on every connection, ``(False)`` when it drops."""
        self._connection_listener = listener

    def _connection_changed(self, *, connected: bool) -> None:
        if self._connection_listener is not None:
            self._connection_listener(connected)

    @property
    def connected(self) -> bool:
        """Whether the connection is open."""
        return self._ws is not None and not self._ws.closed

    async def connect(self) -> bool:
        """Open the connection (no-op when already open)."""
        if self._closing:
            return False
        if self.connected:
            return True
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                self._ws = await self.session.ws_connect(
                    self.ws_url, heartbeat=HEARTBEAT
                )
        except (aiohttp.ClientError, TimeoutError) as err:
            if not self._unreachable_logged:
                _LOGGER.warning("Cannot connect to %s: %s", self.ws_url, err)
                self._unreachable_logged = True
            return False
        if self._unreachable_logged:
            _LOGGER.info("Connected to %s again", self.ws_url)
            self._unreachable_logged = False
        else:
            _LOGGER.debug("Connected to %s", self.ws_url)
        # The firmware streams every frame of the display (binary messages) to
        # new clients: Home Assistant only needs the info events.
        await self.send_json({"event": "live-preview", "enabled": False})
        self._connection_changed(connected=True)
        return True

    async def disconnect(self) -> None:
        """Close the connection and stop reconnecting."""
        self._closing = True
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        self._ws = None

    async def send_json(self, data: dict[str, Any]) -> bool:
        """Send a command; False when the lamp cannot be reached."""
        if not await self.connect() or self._ws is None:
            return False
        try:
            await self._ws.send_json(data)
        except (aiohttp.ClientError, ConnectionError, RuntimeError) as err:
            _LOGGER.warning("Cannot send %s to %s: %s", data, self.ws_url, err)
            return False
        _LOGGER.debug("Sent %s", data)
        return True

    async def rotate_display(self, direction: str) -> bool:
        """Rotate the display by 90 degrees (``right`` or ``left``)."""
        return await self.send_json({"event": "rotate", "direction": direction})

    async def persist_plugin(self) -> bool:
        """Make the active plugin the one the lamp starts with."""
        return await self.send_json({"event": "persist-plugin"})

    async def request_info(self) -> bool:
        """Ask the lamp for an info event."""
        return await self.send_json({"event": "info"})

    def _dispatch(self, message: aiohttp.WSMessage) -> None:
        try:
            data = message.json()
        except ValueError:
            _LOGGER.debug("Ignoring a message that is not JSON: %s", message.data)
            return
        if not isinstance(data, dict) or self._listener is None:
            return
        try:
            self._listener(data)
        except Exception:
            # A bug in the listener must not end the connection.
            _LOGGER.exception("Error handling %s", data)

    async def listen(self) -> None:
        """Handle the messages of the open connection until it closes."""
        if self._ws is None:
            return
        async for message in self._ws:
            if message.type == aiohttp.WSMsgType.TEXT:
                self._dispatch(message)
            elif message.type == aiohttp.WSMsgType.ERROR:
                _LOGGER.debug("WebSocket error: %s", self._ws.exception())
                break
        _LOGGER.debug("Connection to %s closed", self.ws_url)
        if not self._closing:
            self._connection_changed(connected=False)

    async def listen_forever(self) -> None:
        """Stay connected, retrying with an exponential backoff (max 5 min)."""
        self._closing = False
        backoff = 1
        while not self._closing:
            if await self.connect():
                backoff = 1
                await self.listen()
            if self._closing:
                break
            await asyncio.sleep(backoff)
            backoff = min(MAX_BACKOFF, backoff * 2)
