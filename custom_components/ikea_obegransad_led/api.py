"""REST client of the ikea-led-obegraensad firmware (http://<host>/api)."""

import json
import logging
from http import HTTPStatus
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)
#: Size of the raw display data of /api/data (one byte per pixel, 16x16).
DISPLAY_PIXELS = 256


class IkeaObegransadLedError(Exception):
    """The lamp did not do what it was asked."""


class IkeaObegransadLedConnectionError(IkeaObegransadLedError):
    """The lamp cannot be reached (network error or timeout)."""


class IkeaObegransadLedResponseError(IkeaObegransadLedError):
    """The lamp answered with an error or with an unexpected payload."""


class IkeaObegransadLedApiClient:
    """Talk to the lamp over its REST API.

    Every method raises an :class:`IkeaObegransadLedError` when the request
    fails: the firmware answers every request with JSON, a non-200 status
    carrying ``{"error": true, "message": ...}``.
    """

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        """Store the session and the host of the lamp."""
        self.session = session
        self.host = host
        self.base_url = f"http://{host}/api"

    async def _send(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, bytes]:
        """Send a request; the status and the body of the response."""
        url = f"{self.base_url}/{endpoint}"
        _LOGGER.debug("%s %s params=%s json=%s", method, url, params, json_body)
        try:
            async with self.session.request(
                method, url, params=params, json=json_body, timeout=REQUEST_TIMEOUT
            ) as response:
                return response.status, await response.read()
        except TimeoutError as err:
            msg = f"timeout talking to {self.host}"
            raise IkeaObegransadLedConnectionError(msg) from err
        except aiohttp.ClientError as err:
            msg = f"cannot reach {self.host}: {err}"
            raise IkeaObegransadLedConnectionError(msg) from err

    async def _request(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send a request and return its JSON object."""
        status, body = await self._send(
            method, endpoint, params=params, json_body=json_body
        )
        try:
            payload = json.loads(body) if body else None
        except ValueError:
            payload = None
        if status != HTTPStatus.OK:
            detail = payload.get("message") if isinstance(payload, dict) else None
            msg = f"/api/{endpoint} answered {status}: {detail or body[:200]!r}"
            raise IkeaObegransadLedResponseError(msg)
        if not isinstance(payload, dict):
            msg = f"/api/{endpoint} did not answer a JSON object: {body[:200]!r}"
            raise IkeaObegransadLedResponseError(msg)
        _LOGGER.debug("/api/%s: %s", endpoint, payload)
        return payload

    # -- state ---------------------------------------------------------------
    async def get_info(self) -> dict[str, Any]:
        """State of the lamp: brightness, plugins, schedule, network..."""
        return await self._request("GET", "info")

    async def get_config(self) -> dict[str, Any]:
        """Configuration of the lamp (weather location, NTP server...)."""
        return await self._request("GET", "config")

    async def set_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Replace the configuration of the lamp."""
        return await self._request("POST", "config", json_body=config)

    async def set_weather_location(self, location: str) -> None:
        """Change the location of the Weather plugin."""
        config = await self.get_config()
        config["weatherLocation"] = location
        await self.set_config(config)

    async def get_display_data(self) -> bytes:
        """The raw display: one brightness byte (0-255) per pixel."""
        status, body = await self._send("GET", "data")
        if status != HTTPStatus.OK:
            msg = f"/api/data answered {status}"
            raise IkeaObegransadLedResponseError(msg)
        return body

    # -- display -------------------------------------------------------------
    async def set_brightness(self, value: int) -> None:
        """Set the brightness (0-255)."""
        await self._request("PATCH", "brightness", params={"value": value})

    async def set_power(self, *, on: bool) -> None:
        """Switch the display on or off (firmware with /api/power)."""
        await self._request("PATCH", "power", params={"state": "on" if on else "off"})

    async def set_plugin(self, plugin_id: int) -> None:
        """Activate a plugin."""
        await self._request("PATCH", "plugin", params={"id": plugin_id})

    async def get_plugin_id_by_name(self, name: str) -> int | None:
        """The id of a plugin (the name is case-insensitive), None if unknown."""
        info = await self.get_info()
        for plugin in info.get("plugins", []):
            if str(plugin.get("name", "")).lower() == name.lower():
                return plugin.get("id")
        return None

    async def set_plugin_by_name(self, name: str) -> bool:
        """Activate a plugin by name; False when the lamp does not have it."""
        plugin_id = await self.get_plugin_id_by_name(name)
        if plugin_id is None:
            _LOGGER.warning("The lamp has no plugin named %r", name)
            return False
        await self.set_plugin(plugin_id)
        return True

    # -- messages ------------------------------------------------------------
    async def send_message(  # noqa: PLR0913
        self,
        *,
        text: str | None = None,
        graph: list[int] | None = None,
        repeat: int = 1,
        delay: int = 50,
        miny: int | None = None,
        maxy: int | None = None,
        message_id: int | str | None = None,
    ) -> None:
        """Show a scrolling text and/or a graph."""
        params: dict[str, Any] = {"repeat": repeat, "delay": delay}
        if text is not None:
            params["text"] = text
        if message_id is not None:
            params["id"] = message_id
        if graph is not None:
            params["graph"] = ",".join(str(value) for value in graph)
        if miny is not None:
            params["miny"] = miny
        if maxy is not None:
            params["maxy"] = maxy
        await self._request("GET", "message", params=params)

    async def remove_message(self, message_id: int | str) -> None:
        """Remove a message by its id."""
        await self._request("GET", "removemessage", params={"id": message_id})

    # -- schedule and storage ------------------------------------------------
    async def set_schedule(self, schedule: str) -> None:
        """Set (and start) the plugin schedule: a JSON array of items."""
        await self._request("POST", "schedule", params={"schedule": schedule})

    async def start_schedule(self) -> None:
        """Start the plugin schedule."""
        await self._request("GET", "schedule/start")

    async def stop_schedule(self) -> None:
        """Stop the plugin schedule."""
        await self._request("GET", "schedule/stop")

    async def clear_schedule(self) -> None:
        """Delete the plugin schedule."""
        await self._request("GET", "schedule/clear")

    async def clear_storage(self) -> None:
        """Erase the settings stored on the lamp."""
        await self._request("GET", "storage/clear")
