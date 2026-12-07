"""Firmware releases, which build a lamp runs, image checks and downloads."""

import hashlib
from typing import Any

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ikea_obegransad_led.firmware import (
    BOARDS,
    RELEASES_URL,
    FirmwareAsset,
    FirmwareError,
    FirmwareRelease,
    async_download,
    async_fetch_releases,
    check_image,
    identify,
    parse_releases,
    running_firmware,
)

from .conftest import BUILDS, OTA_METADATA, releases_payload

RELEASES = parse_releases(releases_payload())


def image(chip_id: int, size: int = 64) -> bytes:
    """An app image header for ``chip_id``, padded to ``size`` bytes."""
    header = bytes([0xE9, 6, 2, 0x20]) + bytes(8) + chip_id.to_bytes(2, "little")
    return header.ljust(size, b"\0")


def test_parse_releases() -> None:
    payload: list[dict[str, Any]] = [
        {"tag_name": "v9.0.0", "draft": True, "assets": []},
        {"tag_name": "v8.0.0-beta", "prerelease": True, "assets": []},
        {"draft": False},
        {
            "tag_name": "v1.2.0",
            "html_url": "https://example.com/v1.2.0",
            "body": None,
            "assets": [
                {
                    "name": "esp32s3_firmware.bin",
                    "size": 10,
                    "digest": "sha256:abc",
                    "browser_download_url": "https://example.com/s3.bin",
                },
                {"name": "README.md", "size": 1},
            ],
        },
    ]

    (release,) = parse_releases(payload)

    assert (release.version, release.url, release.notes) == (
        "1.2.0",
        "https://example.com/v1.2.0",
        "",
    )
    assert release.assets == {
        "esp32s3": FirmwareAsset("esp32s3", 10, "https://example.com/s3.bin", "abc")
    }
    assert parse_releases({"message": "rate limited"}) == []


def test_boards() -> None:
    assert BOARDS["esp32s3"].updatable
    assert not BOARDS["nodemcuv2"].updatable
    assert {board.chip for board in BOARDS.values()} == {
        "ESP32",
        "ESP32-C3",
        "ESP32-S3",
        "ESP8266",
    }


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (BUILDS["1.0.1"]["esp32dev"], ("esp32dev", "1.0.1")),
        (BUILDS["1.2.0"]["esp32-wemos"], ("esp32-wemos", "1.2.0")),
        # The ESP8266 boards share their sizes: no board.
        (BUILDS["1.2.0"]["nodemcuv2"], (None, None)),
        (123, (None, None)),
        (None, (None, None)),
        (0, (None, None)),
    ],
)
def test_identify(size: int | None, expected: tuple[str | None, str | None]) -> None:
    assert identify(RELEASES, size) == expected


def test_identify_the_board_of_two_versions_of_the_same_size() -> None:
    asset = FirmwareAsset("esp32dev", 100, "u", None)
    releases = [
        FirmwareRelease("1.1.0", "", "", {"esp32dev": asset}),
        FirmwareRelease("1.0.0", "", "", {"esp32dev": asset}),
    ]

    assert identify(releases, 100) == ("esp32dev", None)


def test_running_firmware() -> None:
    official = running_firmware(OTA_METADATA, RELEASES, None)
    assert (official.chip, official.board, official.version, official.board_source) == (
        "ESP32",
        "esp32dev",
        "1.0.1",
        "firmware",
    )

    custom = {**OTA_METADATA, "fwu": 999}
    assert running_firmware(custom, RELEASES, None).chip == "ESP32"
    declared = running_firmware(custom, RELEASES, "esp32s3")
    assert (declared.chip, declared.board, declared.board_source) == (
        "ESP32-S3",
        "esp32s3",
        "options",
    )
    assert running_firmware(custom, RELEASES, "unknown-board").board is None
    assert running_firmware(None, RELEASES, None).chip is None
    assert running_firmware({"hw": "ESP8266"}, RELEASES, None).chip == "ESP8266"


def test_check_image() -> None:
    check_image(image(0x0009), BOARDS["esp32s3"])

    with pytest.raises(FirmwareError, match="not for ESP32-S3"):
        check_image(image(0x0000), BOARDS["esp32s3"])
    with pytest.raises(FirmwareError, match="not a firmware image"):
        check_image(b"PK\x03\x04" + bytes(60), BOARDS["esp32dev"])
    with pytest.raises(FirmwareError, match="not a firmware image"):
        check_image(b"\xe9", BOARDS["esp32dev"])


async def test_fetch_releases(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(RELEASES_URL, json=releases_payload())

    releases = await async_fetch_releases(async_get_clientsession(hass))

    assert [release.version for release in releases] == ["1.2.0", "1.0.1"]
    assert dict(aioclient_mock.mock_calls[0][1].query) == {"per_page": "20"}


@pytest.mark.parametrize(
    "response",
    [{"status": 403}, {"content": b"<html>"}, {"exc": aiohttp.ClientError()}],
)
async def test_fetch_releases_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, response: dict[str, Any]
) -> None:
    aioclient_mock.get(RELEASES_URL, **response)

    with pytest.raises(FirmwareError, match="cannot read the firmware releases"):
        await async_fetch_releases(async_get_clientsession(hass))


async def test_download(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    data = image(0x0000, 100)
    checked = FirmwareAsset(
        "esp32dev", 100, "https://example.com/a.bin", hashlib.sha256(data).hexdigest()
    )
    aioclient_mock.get(checked.url, content=data)
    session = async_get_clientsession(hass)

    assert await async_download(session, checked) == data
    # Without a published digest only the size is checked.
    unchecked = FirmwareAsset("esp32dev", 100, checked.url, None)
    assert await async_download(session, unchecked) == data

    with pytest.raises(FirmwareError, match="SHA-256"):
        await async_download(session, FirmwareAsset("esp32dev", 100, checked.url, "0"))
    with pytest.raises(FirmwareError, match="instead of 99"):
        await async_download(session, FirmwareAsset("esp32dev", 99, checked.url, None))

    aioclient_mock.clear_requests()
    aioclient_mock.get(checked.url, status=404)
    with pytest.raises(FirmwareError, match="cannot download"):
        await async_download(session, checked)
