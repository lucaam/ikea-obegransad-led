"""The REST client: requests, responses and errors."""

import base64
import hashlib

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedApiClient,
    IkeaObegransadLedAuthError,
    IkeaObegransadLedConnectionError,
    IkeaObegransadLedResponseError,
)

from .conftest import HOST, INFO

API = f"http://{HOST}/api"
SUCCESS = {"status": "success", "message": "ok"}


@pytest.fixture
def client(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    """A client of the mocked lamp."""
    return IkeaObegransadLedApiClient(async_get_clientsession(hass), HOST)


def _query(aioclient_mock: AiohttpClientMocker, index: int = -1) -> dict[str, str]:
    return dict(aioclient_mock.mock_calls[index][1].query)


async def test_get_info(client, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{API}/info", json=INFO)

    assert await client.get_info() == INFO


async def test_errors_carry_the_message_of_the_firmware(
    client, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.patch(
        f"{API}/brightness",
        status=422,
        json={"error": True, "message": "Invalid brightness value"},
    )

    with pytest.raises(IkeaObegransadLedResponseError, match="Invalid brightness"):
        await client.set_brightness(300)


@pytest.mark.parametrize(
    "body", [b"Page not found!", b"", b"[1, 2]", b'"text"'], ids=repr
)
async def test_answers_that_are_not_json_objects(
    client, aioclient_mock: AiohttpClientMocker, body: bytes
) -> None:
    aioclient_mock.get(f"{API}/info", content=body)
    aioclient_mock.get(f"{API}/config", status=404, content=body)

    with pytest.raises(IkeaObegransadLedResponseError):
        await client.get_info()
    with pytest.raises(IkeaObegransadLedResponseError, match="404"):
        await client.get_config()


@pytest.mark.parametrize(
    "exc", [aiohttp.ClientConnectionError("refused"), TimeoutError()]
)
async def test_unreachable_lamp(
    client, aioclient_mock: AiohttpClientMocker, exc: Exception
) -> None:
    aioclient_mock.get(f"{API}/info", exc=exc)

    with pytest.raises(IkeaObegransadLedConnectionError):
        await client.get_info()


async def test_display_commands(client, aioclient_mock: AiohttpClientMocker) -> None:
    for endpoint in ("brightness", "power", "plugin"):
        aioclient_mock.patch(f"{API}/{endpoint}", json=SUCCESS)

    await client.set_brightness(42)
    assert _query(aioclient_mock) == {"value": "42"}
    await client.set_power(on=False)
    assert _query(aioclient_mock) == {"state": "off"}
    await client.set_power(on=True)
    assert _query(aioclient_mock) == {"state": "on"}
    await client.set_plugin(3)
    assert _query(aioclient_mock) == {"id": "3"}


async def test_plugins_by_name(client, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{API}/info", json=INFO)
    aioclient_mock.patch(f"{API}/plugin", json=SUCCESS)

    assert await client.get_plugin_id_by_name("ddp") == 4
    assert await client.get_plugin_id_by_name("Nope") is None
    assert await client.set_plugin_by_name("Nope") is False
    assert await client.set_plugin_by_name("Clock") is True
    assert _query(aioclient_mock) == {"id": "3"}


async def test_messages(client, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{API}/message", json=SUCCESS)
    aioclient_mock.get(f"{API}/removemessage", json=SUCCESS)

    await client.send_message(
        text="Hi", graph=[1, 2], repeat=3, delay=60, miny=0, maxy=15, message_id=9
    )
    assert _query(aioclient_mock) == {
        "text": "Hi",
        "graph": "1,2",
        "repeat": "3",
        "delay": "60",
        "miny": "0",
        "maxy": "15",
        "id": "9",
    }
    await client.send_message()
    assert _query(aioclient_mock) == {"repeat": "1", "delay": "50"}
    await client.remove_message(9)
    assert _query(aioclient_mock) == {"id": "9"}


async def test_schedule_and_storage(
    client, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(f"{API}/schedule", json=SUCCESS)
    for endpoint in ("schedule/start", "schedule/stop", "schedule/clear"):
        aioclient_mock.get(f"{API}/{endpoint}", json=SUCCESS)
    aioclient_mock.get(f"{API}/storage/clear", json=SUCCESS)

    await client.set_schedule("[]")
    assert _query(aioclient_mock) == {"schedule": "[]"}
    await client.start_schedule()
    await client.stop_schedule()
    await client.clear_schedule()
    await client.clear_storage()

    assert [str(c[1]) for c in aioclient_mock.mock_calls[1:]] == [
        f"{API}/schedule/start",
        f"{API}/schedule/stop",
        f"{API}/schedule/clear",
        f"{API}/storage/clear",
    ]


async def test_weather_location(client, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{API}/config", json={"weatherLocation": "Milan", "x": 1})
    aioclient_mock.post(f"{API}/config", json=SUCCESS)

    await client.set_weather_location("Rome")

    method, _, body, _ = aioclient_mock.mock_calls[-1]
    assert method.lower() == "post"
    assert body == {"weatherLocation": "Rome", "x": 1}


async def test_display_data(client, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{API}/data", content=bytes(range(256)))

    assert await client.get_display_data() == bytes(range(256))

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/data", status=500)
    with pytest.raises(IkeaObegransadLedResponseError):
        await client.get_display_data()


async def test_weather_location_already_set(
    client, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{API}/config", json={"weatherLocation": "Rome"})

    # The lamp writes its configuration to the flash: nothing is sent.
    assert await client.set_weather_location("Rome") is False
    assert [c[0].lower() for c in aioclient_mock.mock_calls] == ["get"]


ROOT = f"http://{HOST}"


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"json": {"hw": "ESP32", "fwu": 10}}, {"hw": "ESP32", "fwu": 10}),
        ({"status": 404, "content": b"Page not found!"}, None),
        ({"content": b"not json"}, None),
        ({"json": [1]}, None),
    ],
)
async def test_ota_metadata(
    client, aioclient_mock: AiohttpClientMocker, response, expected
) -> None:
    aioclient_mock.get(f"{ROOT}/ota/metadata", **response)

    assert await client.get_ota_metadata() == expected


async def test_upload_firmware(client, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{ROOT}/ota/start", content=b"OK")
    aioclient_mock.post(f"{ROOT}/ota/upload", content=b"OK")
    firmware = b"\xe9firmware"

    await client.upload_firmware(firmware, username="admin", password="secret")

    start, upload = aioclient_mock.mock_calls
    basic = "Basic " + base64.b64encode(b"admin:secret").decode()
    assert start[3] == upload[3] == {"Authorization": basic}
    assert dict(start[1].query) == {
        "mode": "fr",
        "hash": hashlib.md5(firmware).hexdigest(),  # noqa: S324
    }
    assert upload[0].lower() == "post"
    assert isinstance(upload[2], aiohttp.FormData)


@pytest.mark.parametrize(
    ("start", "upload", "error", "match"),
    [
        (401, 200, IkeaObegransadLedAuthError, "OTA user name or password"),
        (200, 401, IkeaObegransadLedAuthError, "OTA user name or password"),
        (400, 200, IkeaObegransadLedResponseError, r"\(400\): Update error"),
        (200, 400, IkeaObegransadLedResponseError, r"\(400\): Update error"),
    ],
)
async def test_upload_firmware_errors(
    client, aioclient_mock: AiohttpClientMocker, start, upload, error, match
) -> None:
    aioclient_mock.get(f"{ROOT}/ota/start", status=start, content=b"Update error")
    aioclient_mock.post(f"{ROOT}/ota/upload", status=upload, content=b"Update error")

    with pytest.raises(error, match=match):
        await client.upload_firmware(b"\xe9", username="admin", password="x")


async def test_brightness_schedule(client, aioclient_mock: AiohttpClientMocker) -> None:
    answer = {"baseBrightness": 200, "brightness": 20, "brightnessSchedule": {}}
    aioclient_mock.put(f"{API}/brightness-schedule", json=answer)
    schedule = {
        "enabled": True,
        "startTime": "22:00",
        "endTime": "07:00",
        "brightness": 20,
    }

    assert await client.set_brightness_schedule(schedule) == answer
    assert aioclient_mock.mock_calls[-1][2] == schedule
