"""The firmware update: versions, what it tells, the install and its errors."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.update import (
    ATTR_IN_PROGRESS,
    ATTR_INSTALLED_VERSION,
    ATTR_LATEST_VERSION,
    ATTR_RELEASE_SUMMARY,
    ATTR_RELEASE_URL,
    SERVICE_INSTALL,
)
from homeassistant.components.update import (
    DOMAIN as UPDATE_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedAuthError,
    IkeaObegransadLedConnectionError,
    IkeaObegransadLedResponseError,
)
from custom_components.ikea_obegransad_led.const import (
    CONF_BOARD,
    CONF_OTA_PASSWORD,
    CONF_OTA_USERNAME,
)
from custom_components.ikea_obegransad_led.firmware import FirmwareError

from .conftest import BUILDS, DOWNLOAD

UPDATE = "update.ikea_obegransad_led_wall_light_firmware"
ESP32DEV_URL = f"{DOWNLOAD}/v1.2.0/esp32dev_firmware.bin"


def image(chip_id: int, size: int) -> bytes:
    """An app image for ``chip_id`` of ``size`` bytes."""
    header = bytes([0xE9, 6, 2, 0x20]) + bytes(8) + chip_id.to_bytes(2, "little")
    return header.ljust(size, b"\0")


@pytest.fixture(autouse=True)
def fast_restart() -> Generator[None]:
    """No waiting between the questions to the restarting lamp."""
    with patch("custom_components.ikea_obegransad_led.update.RESTART_POLL", 0):
        yield


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, options: dict[str, Any] | None = None
) -> None:
    if options:
        hass.config_entries.async_update_entry(entry, options=options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _install(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        UPDATE_DOMAIN, SERVICE_INSTALL, {ATTR_ENTITY_ID: UPDATE}, blocking=True
    )


def _entity(hass: HomeAssistant) -> Any:
    return hass.data["entity_components"][UPDATE_DOMAIN].get_entity(UPDATE)


def _answers(*answers: Any) -> AsyncMock:
    """A mock that gives ``answers`` in turn (raising exceptions), then the last."""
    pending = list(answers)

    async def answer(*args: Any, **kwargs: Any) -> Any:
        value = pending.pop(0) if len(pending) > 1 else pending[0]
        if isinstance(value, Exception):
            raise value
        return value

    return AsyncMock(side_effect=answer)


DOWN = IkeaObegransadLedConnectionError("restarting")


@pytest.mark.usefixtures("init_integration")
async def test_an_official_build_is_recognized(hass: HomeAssistant) -> None:
    state = hass.states.get(UPDATE)

    assert state.state == STATE_ON
    assert state.attributes[ATTR_INSTALLED_VERSION] == "1.0.1"
    assert state.attributes[ATTR_LATEST_VERSION] == "1.2.0"
    assert state.attributes[ATTR_RELEASE_URL].endswith("/releases/tag/v1.2.0")
    assert state.attributes[ATTR_RELEASE_SUMMARY] is None
    assert await _entity(hass).async_release_notes() == "## 1.2.0\n\n* things"


async def test_another_build(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    ota_metadata: dict[str, Any],
) -> None:
    ota_metadata["fwu"] = 1234
    await _setup(hass, config_entry, {CONF_BOARD: "esp32dev"})

    state = hass.states.get(UPDATE)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_INSTALLED_VERSION] == "unknown"
    assert "another build" in state.attributes[ATTR_RELEASE_SUMMARY]


async def test_the_board_must_be_known(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    ota_metadata: dict[str, Any],
) -> None:
    ota_metadata["fwu"] = 1234
    await _setup(hass, config_entry)

    assert (
        "Choose the board" in hass.states.get(UPDATE).attributes[ATTR_RELEASE_SUMMARY]
    )
    with pytest.raises(ServiceValidationError):
        await _install(hass)
    mock_client.upload_firmware.assert_not_called()


async def test_firmware_without_ota_metadata(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    mock_client.get_ota_metadata.return_value = None
    await _setup(hass, config_entry)

    # Nothing tells the board: no update is offered.
    assert hass.states.get(UPDATE).state == STATE_UNKNOWN


async def test_esp8266_boards_are_not_updated(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
) -> None:
    mock_client.get_ota_metadata.return_value = None
    await _setup(hass, config_entry, {CONF_BOARD: "nodemcuv2"})

    assert "ESP8266" in hass.states.get(UPDATE).attributes[ATTR_RELEASE_SUMMARY]
    with pytest.raises(ServiceValidationError):
        await _install(hass)


async def test_no_update_entity_on_esp8266(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    ota_metadata: dict[str, Any],
) -> None:
    ota_metadata.update(hw="ESP8266", fwu=BUILDS["1.2.0"]["nodemcuv2"])
    await _setup(hass, config_entry)

    assert hass.states.get(UPDATE) is None


async def test_without_releases(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    mock_releases: AsyncMock,
) -> None:
    mock_releases.side_effect = FirmwareError("offline")
    await _setup(hass, config_entry)

    state = hass.states.get(UPDATE)
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_LATEST_VERSION] is None
    assert state.attributes[ATTR_RELEASE_URL] is None
    entity = _entity(hass)
    assert await entity.async_release_notes() is None
    with pytest.raises(HomeAssistantError):
        await entity.async_install(None, backup=False)


@pytest.mark.parametrize(
    "restart",
    ["went down", "new firmware size", "uptime went back"],
)
async def test_install(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    info: dict[str, Any],
    ota_metadata: dict[str, Any],
    aioclient_mock: AiohttpClientMocker,
    restart: str,
) -> None:
    size = BUILDS["1.2.0"]["esp32dev"]
    firmware = image(0x0000, size)
    aioclient_mock.get(ESP32DEV_URL, content=firmware)
    hass.config_entries.async_update_entry(
        init_integration,
        options={CONF_OTA_USERNAME: "me", CONF_OTA_PASSWORD: "secret"},
    )
    old, new = dict(ota_metadata), {**ota_metadata, "fwu": size}
    later = {**info, "uptime": info["uptime"] + 5}
    if restart == "went down":
        mock_client.get_info = _answers(later, DOWN, {**info, "uptime": 99999})
        mock_client.get_ota_metadata = _answers(old, new)
    elif restart == "new firmware size":
        mock_client.get_info = _answers(later)
        mock_client.get_ota_metadata = _answers(old, new)
    else:  # firmware without OTA metadata after the update
        mock_client.get_info = _answers(later, {**info, "uptime": 2})
        mock_client.get_ota_metadata = _answers(old, None)

    await _install(hass)

    mock_client.upload_firmware.assert_awaited_once_with(
        firmware, username="me", password="secret"
    )
    state = hass.states.get(UPDATE)
    assert state.attributes[ATTR_IN_PROGRESS] is False
    if restart != "uptime went back":
        assert state.attributes[ATTR_INSTALLED_VERSION] == "1.2.0"
        assert state.state == "off"


@pytest.mark.parametrize(
    ("prepare", "message"),
    [
        (lambda m, a, c: a.get(ESP32DEV_URL, status=404), "cannot download"),
        (
            lambda m, a, c: a.get(ESP32DEV_URL, content=image(0x0009, c)),
            "not for ESP32",
        ),
        (
            lambda m, a, c: (
                a.get(ESP32DEV_URL, content=image(0, c)),
                setattr(
                    m.upload_firmware,
                    "side_effect",
                    IkeaObegransadLedResponseError("the update failed (400): MD5"),
                ),
            ),
            "MD5",
        ),
    ],
    ids=["download", "wrong chip", "rejected"],
)
@pytest.mark.usefixtures("init_integration")
async def test_failed_installs(
    hass: HomeAssistant,
    mock_client: MagicMock,
    aioclient_mock: AiohttpClientMocker,
    prepare: Any,
    message: str,
) -> None:
    prepare(mock_client, aioclient_mock, BUILDS["1.2.0"]["esp32dev"])

    with pytest.raises(HomeAssistantError, match=message):
        await _install(hass)

    assert hass.states.get(UPDATE).attributes[ATTR_IN_PROGRESS] is False


@pytest.mark.usefixtures("init_integration")
async def test_wrong_ota_credentials(
    hass: HomeAssistant, mock_client: MagicMock, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(ESP32DEV_URL, content=image(0, BUILDS["1.2.0"]["esp32dev"]))
    mock_client.upload_firmware.side_effect = IkeaObegransadLedAuthError("401")

    with pytest.raises(HomeAssistantError) as raised:
        await _install(hass)

    assert raised.value.translation_key == "ota_auth_failed"


@pytest.mark.usefixtures("init_integration")
async def test_the_lamp_does_not_come_back(
    hass: HomeAssistant,
    mock_client: MagicMock,
    info: dict[str, Any],
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.get(ESP32DEV_URL, content=image(0, BUILDS["1.2.0"]["esp32dev"]))
    # Always answering, with the old firmware and a growing uptime.
    mock_client.get_info.return_value = {**info, "uptime": 99999}

    with (
        patch("custom_components.ikea_obegransad_led.update.RESTART_TIMEOUT", 0.05),
        pytest.raises(HomeAssistantError, match="did not come back"),
    ):
        await _install(hass)


async def test_no_build_for_the_board(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    ota_metadata: dict[str, Any],
) -> None:
    ota_metadata["fwu"] = 1234
    await _setup(hass, config_entry, {CONF_BOARD: "esp32c3"})

    with pytest.raises(HomeAssistantError) as raised:
        await _install(hass)

    assert raised.value.translation_key == "firmware_not_found"


async def test_the_build_must_fit(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_websocket: MagicMock,
    ota_metadata: dict[str, Any],
) -> None:
    ota_metadata["fwa"] = 1000
    await _setup(hass, config_entry)

    with pytest.raises(HomeAssistantError) as raised:
        await _install(hass)

    assert raised.value.translation_key == "firmware_too_large"
    mock_client.upload_firmware.assert_not_called()
