"""Config flow: setup by host name and reconfiguration."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ikea_obegransad_led.api import (
    IkeaObegransadLedConnectionError,
)
from custom_components.ikea_obegransad_led.config_flow import normalize_host
from custom_components.ikea_obegransad_led.const import (
    CONF_BOARD,
    CONF_OTA_PASSWORD,
    CONF_OTA_USERNAME,
    CONF_WEATHER_LOCATION,
    DOMAIN,
)

from .conftest import HOST


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """No real setup after the flow creates or reloads the entry."""
    with patch(
        "custom_components.ikea_obegransad_led.async_setup_entry", return_value=True
    ) as setup:
        yield setup


async def _user_flow(hass: HomeAssistant, user_input: dict[str, Any]) -> Any:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_user_flow_creates_the_entry(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    result = await _user_flow(
        hass, {CONF_HOST: f" {HOST} ", CONF_WEATHER_LOCATION: " Milan "}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"IKEA LED Matrix ({HOST})"
    assert result["data"] == {CONF_HOST: HOST, CONF_WEATHER_LOCATION: "Milan"}
    assert result["result"].unique_id == HOST
    assert result["result"].version == 2


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (IkeaObegransadLedConnectionError("down"), "cannot_connect"),
        (RuntimeError("bug"), "unknown"),
    ],
)
async def test_user_flow_errors_and_recovery(
    hass: HomeAssistant,
    mock_client: MagicMock,
    info: dict[str, Any],
    side_effect: Exception,
    error: str,
) -> None:
    mock_client.get_info.side_effect = side_effect

    result = await _user_flow(hass, {CONF_HOST: HOST})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_client.get_info.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_needs_no_plugin(
    hass: HomeAssistant, mock_client: MagicMock, info: dict[str, Any]
) -> None:
    # Messages show over any plugin: a lamp without DDP is set up too.
    info["plugins"] = [{"id": 1, "name": "Draw"}]

    result = await _user_flow(hass, {CONF_HOST: HOST})

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("typed", "host"),
    [
        ("http://192.168.1.5/", "192.168.1.5"),
        ("192.168.1.5/api/info", "192.168.1.5"),
        ("https://user:pw@lamp.lan:8080/x?y", "lamp.lan:8080"),
        ("  ikea-led.lan  ", "ikea-led.lan"),
        ("http://[fe80::1]:80/", "[fe80::1]:80"),
        ("", ""),
        ("http://", ""),
        ("http://[fe80::1/", ""),
    ],
)
def test_normalize_host(typed: str, host: str) -> None:
    assert normalize_host(typed) == host


async def test_user_flow_takes_a_pasted_url(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    result = await _user_flow(hass, {CONF_HOST: "http://192.168.1.5/"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.5"
    assert result["result"].unique_id == "192.168.1.5"


async def test_user_flow_without_a_host(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    result = await _user_flow(hass, {CONF_HOST: "http:// "})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_host"}
    mock_client.get_info.assert_not_called()


async def test_user_flow_aborts_for_a_configured_lamp(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    result = await _user_flow(hass, {CONF_HOST: HOST.upper()})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_changes_the_host(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "http://192.168.1.60/"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data[CONF_HOST] == "192.168.1.60"
    assert config_entry.unique_id == "192.168.1.60"
    assert config_entry.title == "IKEA LED Matrix (192.168.1.60)"


async def test_reconfigure_with_the_same_host(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    result = await config_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"


async def test_reconfigure_errors(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    mock_client.get_info.side_effect = IkeaObegransadLedConnectionError("down")
    result = await config_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.168.1.60"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert config_entry.data[CONF_HOST] == HOST


async def test_reconfigure_to_the_host_of_another_lamp(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    MockConfigEntry(
        domain=DOMAIN, version=2, unique_id="other.lan", data={CONF_HOST: "other.lan"}
    ).add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "other.lan"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_HOST] == HOST


async def test_options_flow(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_BOARD: "esp32s3", CONF_OTA_USERNAME: "me", CONF_OTA_PASSWORD: "secret"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        CONF_BOARD: "esp32s3",
        CONF_OTA_USERNAME: "me",
        CONF_OTA_PASSWORD: "secret",
    }


async def test_options_flow_detects_the_board(
    hass: HomeAssistant, mock_client: MagicMock, config_entry: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_BOARD: "esp32dev"}
    )
    result = await hass.config_entries.options.async_init(config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_BOARD: "auto", CONF_OTA_USERNAME: "admin", CONF_OTA_PASSWORD: "x"},
    )

    # "auto": the board comes from the firmware again.
    assert CONF_BOARD not in config_entry.options
