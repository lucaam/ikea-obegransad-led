"""Config flow: set up a lamp by host name, or change the host of one."""

import logging
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import IkeaObegransadLedApiClient, IkeaObegransadLedError
from .const import (
    CONF_BOARD,
    CONF_OTA_PASSWORD,
    CONF_OTA_USERNAME,
    CONF_WEATHER_LOCATION,
    DEFAULT_HOST,
    DEFAULT_OTA_PASSWORD,
    DEFAULT_OTA_USERNAME,
    DOMAIN,
    ENTRY_VERSION,
)
from .firmware import BOARDS

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
        vol.Optional(CONF_WEATHER_LOCATION, default=""): str,
    }
)
RECONFIGURE_SCHEMA = vol.Schema({vol.Required(CONF_HOST): str})


def normalize_host(text: str) -> str:
    """The host (and port) of what was typed: a pasted URL works too.

    ``http://192.168.1.5/``, ``192.168.1.5/api/info`` and ``192.168.1.5``
    all give ``192.168.1.5``; a port is kept.
    """
    text = text.strip()
    if "://" not in text:
        text = f"http://{text}"
    try:
        netloc = urlsplit(text).netloc
    except ValueError:
        return ""
    return netloc.rpartition("@")[2].strip()


#: Board option meaning "tell it from the firmware".
BOARD_AUTO = "auto"
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_BOARD, default=BOARD_AUTO): SelectSelector(
            SelectSelectorConfig(
                options=[BOARD_AUTO, *BOARDS],
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="board",
            )
        ),
        vol.Required(CONF_OTA_USERNAME, default=DEFAULT_OTA_USERNAME): str,
        vol.Required(CONF_OTA_PASSWORD, default=DEFAULT_OTA_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class IkeaObegransadLedFlowHandler(ConfigFlow, domain=DOMAIN):
    """Config flow of the IKEA OBEGRÄNSAD Led integration."""

    VERSION = ENTRY_VERSION

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:  # noqa: ARG004
        """The options: board and OTA credentials."""
        return IkeaObegransadLedOptionsFlow()

    async def _async_validate(self, host: str) -> dict[str, str]:
        """Errors of the form for ``host`` (empty: the lamp answered)."""
        if not host:
            return {"base": "invalid_host"}
        client = IkeaObegransadLedApiClient(async_get_clientsession(self.hass), host)
        try:
            await client.get_info()
        except IkeaObegransadLedError as err:
            _LOGGER.debug("Cannot connect to %s: %s", host, err)
            return {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error while connecting to %s", host)
            return {"base": "unknown"}
        # No plugin is required: messages show over any plugin (DDP, when the
        # lamp has it, only leaves the display blank afterwards).
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host of the lamp."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            await self.async_set_unique_id(host.lower())
            self._abort_if_unique_id_configured()
            errors = await self._async_validate(host)
            if not errors:
                return self.async_create_entry(
                    title=f"IKEA LED Matrix ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_WEATHER_LOCATION: user_input.get(
                            CONF_WEATHER_LOCATION, ""
                        ).strip(),
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            description_placeholders={"host_example": DEFAULT_HOST},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host of a lamp (e.g. after its IP address changed)."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            unique_id = host.lower()
            if unique_id != entry.unique_id:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
            errors = await self._async_validate(host)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=unique_id,
                    title=f"IKEA LED Matrix ({host})",
                    data={**entry.data, CONF_HOST: host},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                RECONFIGURE_SCHEMA, user_input or {CONF_HOST: entry.data[CONF_HOST]}
            ),
            description_placeholders={"host_example": DEFAULT_HOST},
            errors=errors,
        )


class IkeaObegransadLedOptionsFlow(OptionsFlow):
    """Board of the lamp and credentials of its firmware updates."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and save the options."""
        if user_input is not None:
            options = dict(user_input)
            if options.get(CONF_BOARD) == BOARD_AUTO:
                options.pop(CONF_BOARD)
            return self.async_create_entry(data=options)
        current = {CONF_BOARD: BOARD_AUTO, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, current),
        )
