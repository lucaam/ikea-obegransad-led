"""The WebSocket client: connection, commands, messages, reconnection."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from custom_components.ikea_obegransad_led.websocket import IkeaObegransadWebSocket

HOST = "ikea-led.lan"


class FakeConnection:
    """An open WebSocket that yields the given messages, then closes."""

    def __init__(self, messages: list[aiohttp.WSMessage]) -> None:
        self.messages = messages
        self.closed = False
        self.sent: list[dict[str, Any]] = []
        self.send_json = AsyncMock(side_effect=self.sent.append)
        self.exception = MagicMock(return_value=None)

    async def close(self) -> None:
        self.closed = True

    def __aiter__(self) -> "FakeConnection":
        return self

    async def __anext__(self) -> aiohttp.WSMessage:
        if not self.messages:
            self.closed = True
            raise StopAsyncIteration
        return self.messages.pop(0)


def text(data: str) -> aiohttp.WSMessage:
    return aiohttp.WSMessage(aiohttp.WSMsgType.TEXT, data, None)


def websocket(*connections: Any) -> tuple[IkeaObegransadWebSocket, MagicMock]:
    session = MagicMock()
    session.ws_connect = AsyncMock(side_effect=list(connections))
    return IkeaObegransadWebSocket(session, HOST), session


async def test_connect_turns_the_live_preview_off() -> None:
    connection = FakeConnection([])
    client, session = websocket(connection)

    assert await client.connect()
    assert await client.connect()  # already open

    session.ws_connect.assert_awaited_once_with(f"ws://{HOST}/ws", heartbeat=30)
    assert connection.sent == [{"event": "live-preview", "enabled": False}]
    assert client.connected


async def test_commands() -> None:
    connection = FakeConnection([])
    client, _ = websocket(connection)

    assert await client.rotate_display("left")
    assert await client.persist_plugin()
    assert await client.request_info()

    assert connection.sent[1:] == [
        {"event": "rotate", "direction": "left"},
        {"event": "persist-plugin"},
        {"event": "info"},
    ]


async def test_commands_fail_when_the_lamp_is_unreachable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, _ = websocket(
        aiohttp.ClientConnectionError("refused"), aiohttp.ClientConnectionError("x")
    )

    assert not await client.rotate_display("right")
    assert not await client.persist_plugin()
    # One warning per outage, not one per attempt.
    assert caplog.text.count("Cannot connect") == 1


async def test_a_failed_send_is_reported() -> None:
    connection = FakeConnection([])
    client, _ = websocket(connection)
    assert await client.connect()
    connection.send_json.side_effect = ConnectionResetError("gone")

    assert not await client.request_info()


async def test_listen_dispatches_json_objects() -> None:
    received: list[dict[str, Any]] = []
    connection = FakeConnection(
        [
            text('{"event": "info", "plugin": 2}'),
            text("not json"),
            text("[1, 2]"),
            aiohttp.WSMessage(aiohttp.WSMsgType.BINARY, b"\x00" * 256, None),
            text('{"event": "info", "plugin": 3}'),
        ]
    )
    client, _ = websocket(connection)
    client.set_listener(received.append)
    assert await client.connect()

    await client.listen()

    assert received == [{"event": "info", "plugin": 2}, {"event": "info", "plugin": 3}]


async def test_a_failing_listener_does_not_end_the_connection(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls = []

    def listener(data: dict[str, Any]) -> None:
        calls.append(data)
        msg = "bug"
        raise ValueError(msg)

    connection = FakeConnection([text('{"a": 1}'), text('{"b": 2}')])
    client, _ = websocket(connection)
    client.set_listener(listener)
    assert await client.connect()

    await client.listen()

    assert len(calls) == 2
    assert "Error handling" in caplog.text


async def test_listen_stops_on_errors() -> None:
    connection = FakeConnection(
        [aiohttp.WSMessage(aiohttp.WSMsgType.ERROR, None, None), text('{"a": 1}')]
    )
    received: list[dict[str, Any]] = []
    client, _ = websocket(connection)
    client.set_listener(received.append)
    assert await client.connect()

    await client.listen()

    assert received == []


async def test_listen_without_connection() -> None:
    client, _ = websocket()

    await client.listen()  # nothing to do


async def test_listen_forever_reconnects_with_backoff(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, session = websocket(
        aiohttp.ClientConnectionError("refused"),
        TimeoutError(),
        FakeConnection([text('{"event": "info"}')]),
    )
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        sleeps.append(delay)
        if len(sleeps) == 3:
            await client.disconnect()

    with patch("custom_components.ikea_obegransad_led.websocket.asyncio.sleep", sleep):
        await client.listen_forever()

    # Two failures (1 s, 2 s), a session, then 1 s again after it closed.
    assert sleeps == [1, 2, 1]
    assert session.ws_connect.await_count == 3
    assert "Connected to ws://ikea-led.lan/ws again" in caplog.text
    assert not client.connected
    assert not await client.connect()  # closing: no new connection


async def test_disconnect_closes_the_connection() -> None:
    connection = FakeConnection([])
    client, _ = websocket(connection)
    assert await client.connect()

    await client.disconnect()

    assert connection.closed
    assert not client.connected


async def test_listen_forever_can_be_cancelled() -> None:
    client, _ = websocket(*[aiohttp.ClientConnectionError("x")] * 100)

    task = asyncio.create_task(client.listen_forever())
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_listen_forever_ends_when_closed_while_listening() -> None:
    client, session = websocket(FakeConnection([text('{"event": "info"}')]))
    # The entry is unloaded while a message is handled.
    client.set_listener(lambda _: setattr(client, "_closing", True))

    with patch(
        "custom_components.ikea_obegransad_led.websocket.asyncio.sleep"
    ) as sleep:
        await client.listen_forever()

    sleep.assert_not_called()
    session.ws_connect.assert_awaited_once()


async def test_connection_listener() -> None:
    changes: list[bool] = []
    client, _ = websocket(
        FakeConnection([text('{"event": "info"}')]), FakeConnection([])
    )
    client.set_connection_listener(changes.append)

    assert await client.connect()
    await client.listen()  # the lamp closes the connection
    assert changes == [True, False]

    assert await client.connect()
    await client.disconnect()  # Home Assistant closes it: no "dropped"
    await client.listen()
    assert changes == [True, False, True]


async def test_without_connection_listener() -> None:
    client, _ = websocket(FakeConnection([]))
    client.set_connection_listener(None)

    assert await client.connect()
    await client.listen()


async def test_live_preview_and_frames() -> None:
    frames: list[bytes] = []
    first = FakeConnection(
        [
            aiohttp.WSMessage(aiohttp.WSMsgType.BINARY, bytes(range(256)), None),
            aiohttp.WSMessage(aiohttp.WSMsgType.BINARY, b"\x01" * 10, None),
        ]
    )
    second = FakeConnection([])
    client, _ = websocket(first, second)
    client.set_frame_listener(frames.append)

    # Not connected: remembered for the next connection.
    assert not await client.set_live_preview(enabled=True)
    assert await client.connect()
    assert first.sent == [{"event": "live-preview", "enabled": True}]
    await client.listen()
    assert frames == [bytes(range(256))]  # the short frame is ignored

    assert await client.connect()  # the first connection closed
    assert await client.set_live_preview(enabled=False)
    assert await client.send_event("led", index=3, status=255)
    assert second.sent == [
        {"event": "live-preview", "enabled": True},
        {"event": "live-preview", "enabled": False},
        {"event": "led", "index": 3, "status": 255},
    ]


async def test_frames_without_listener_or_with_a_failing_one(
    caplog: pytest.LogCaptureFixture,
) -> None:
    frame = aiohttp.WSMessage(aiohttp.WSMsgType.BINARY, bytes(256), None)
    client, _ = websocket(FakeConnection([frame, frame]))
    assert await client.connect()
    await client.listen()  # no listener: nothing happens

    def failing(data: bytes) -> None:
        msg = "bug"
        raise ValueError(msg)

    client2, _ = websocket(FakeConnection([frame, frame]))
    client2.set_frame_listener(failing)
    assert await client2.connect()
    await client2.listen()

    assert "Error handling a frame" in caplog.text


async def test_other_messages_are_skipped() -> None:
    received: list[dict[str, Any]] = []
    connection = FakeConnection(
        [aiohttp.WSMessage(aiohttp.WSMsgType.PONG, b"", None), text('{"a": 1}')]
    )
    client, _ = websocket(connection)
    client.set_listener(received.append)
    assert await client.connect()

    await client.listen()

    assert received == [{"a": 1}]
