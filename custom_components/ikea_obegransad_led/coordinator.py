"""State of the lamp: polled over REST, pushed over the WebSocket."""

import logging
from collections.abc import Awaitable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import IkeaObegransadLedApiClient, IkeaObegransadLedError
from .const import DOMAIN, SCAN_INTERVAL
from .websocket import IkeaObegransadWebSocket

_LOGGER = logging.getLogger(__name__)

type IkeaObegransadLedConfigEntry = ConfigEntry[IkeaObegransadLedDataUpdateCoordinator]

#: Keys of a WebSocket info event that are not state: the event name and the
#: content of the display (256 values).
PUSH_ONLY_KEYS = frozenset({"event", "data"})


class IkeaObegransadLedDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """The last /api/info of the lamp, updated by its WebSocket events.

    The info events of the WebSocket carry only part of /api/info (no network
    details, no matrix size): they are merged into the last state instead of
    replacing it.
    """

    config_entry: IkeaObegransadLedConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: IkeaObegransadLedConfigEntry,
        client: IkeaObegransadLedApiClient,
        websocket: IkeaObegransadWebSocket,
    ) -> None:
        """Poll the lamp every SCAN_INTERVAL."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.websocket = websocket
        #: Location of the Weather plugin (from /api/config), None if unknown.
        self.weather_location: str | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            info = await self.client.get_info()
        except IkeaObegransadLedError as err:
            raise UpdateFailed(str(err)) from err
        if self.weather_location is None:
            await self.async_refresh_weather_location()
        return info

    async def async_refresh_weather_location(self) -> None:
        """Read the weather location from the lamp (kept when that fails)."""
        try:
            config = await self.client.get_config()
        except IkeaObegransadLedError as err:
            _LOGGER.debug("Cannot read the configuration of the lamp: %s", err)
            return
        self.weather_location = str(config.get("weatherLocation") or "")

    async def async_websocket_command(self, command: Awaitable[bool]) -> None:
        """Await a WebSocket command; an error when the lamp is not connected."""
        if not await command:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="websocket_unavailable",
                translation_placeholders={"host": self.client.host},
            )

    @callback
    def async_handle_push(self, payload: dict[str, Any]) -> None:
        """Merge a WebSocket info event into the state."""
        if payload.get("event") != "info":
            return
        update = {k: v for k, v in payload.items() if k not in PUSH_ONLY_KEYS}
        self.async_set_updated_data({**(self.data or {}), **update})

    # -- views of the state used by several platforms -----------------------
    @property
    def plugins(self) -> dict[str, int]:
        """Plugin ids by name."""
        return {
            plugin["name"]: plugin["id"]
            for plugin in self.data.get("plugins", [])
            if "name" in plugin and "id" in plugin
        }

    @property
    def active_plugin_name(self) -> str | None:
        """Name of the active plugin."""
        active = self.data.get("plugin")
        return next(
            (name for name, plugin_id in self.plugins.items() if plugin_id == active),
            None,
        )

    @property
    def brightness(self) -> int:
        """Brightness of the display (0-255)."""
        return int(self.data.get("brightness") or 0)

    @property
    def supports_power(self) -> bool:
        """Whether the firmware switches the display on and off (/api/power)."""
        return "power" in self.data

    @property
    def is_on(self) -> bool:
        """Whether the display shows something."""
        if self.supports_power and not self.data["power"]:
            return False
        return self.brightness > 0

    @property
    def schedule(self) -> list[dict[str, Any]]:
        """The plugin schedule."""
        return list(self.data.get("schedule") or [])
