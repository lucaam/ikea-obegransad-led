"""State of the lamp: polled over REST, pushed over the WebSocket.

Also the releases of the firmware, read from GitHub every few hours.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import IkeaObegransadLedApiClient, IkeaObegransadLedError
from .const import (
    CONF_BOARD,
    CONNECTED_SCAN_INTERVAL,
    DOMAIN,
    FIRMWARE_SCAN_INTERVAL,
    SCAN_INTERVAL,
)
from .firmware import (
    FirmwareError,
    FirmwareRelease,
    RunningFirmware,
    async_fetch_releases,
    running_firmware,
)
from .websocket import FRAME_SIZE, IkeaObegransadWebSocket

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
        self.firmware = IkeaObegransadFirmwareCoordinator(hass, entry)
        #: Location of the Weather plugin (from /api/config), None if unknown.
        self.weather_location: str | None = None
        #: /ota/metadata (chip family, firmware sizes); None if not available.
        self.ota_metadata: dict[str, Any] | None = None
        self._ota_metadata_read = False
        self._was_connected = False
        #: The last frame of the display (from info events and the live
        #: preview), None until one arrived.
        self.frame: bytes | None = None
        self._frame_listeners: list[Callable[[bytes], None]] = []

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            info = await self.client.get_info()
        except IkeaObegransadLedError as err:
            raise UpdateFailed(str(err)) from err
        if self.weather_location is None:
            await self.async_refresh_weather_location()
        if not self._ota_metadata_read or self._restarted(info):
            await self.async_refresh_ota_metadata()
        return info

    def _restarted(self, info: dict[str, Any]) -> bool:
        """Whether the lamp restarted since the last poll (e.g. updated)."""
        before = (self.data or {}).get("uptime")
        now = info.get("uptime")
        return isinstance(before, int) and isinstance(now, int) and now < before

    async def async_refresh_ota_metadata(self) -> None:
        """Read the chip and the firmware size (once: they change with updates)."""
        try:
            self.ota_metadata = await self.client.get_ota_metadata()
        except IkeaObegransadLedError as err:
            _LOGGER.debug("Cannot read the OTA metadata of the lamp: %s", err)
            return
        self._ota_metadata_read = True

    @property
    def running_firmware(self) -> RunningFirmware:
        """Chip, board and version of the firmware of the lamp."""
        return running_firmware(
            self.ota_metadata,
            self.firmware.data or [],
            self.config_entry.options.get(CONF_BOARD),
        )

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
    def async_websocket_connection(self, connected: bool) -> None:  # noqa: FBT001
        """Poll slowly while the lamp pushes its changes, often otherwise.

        When the connection drops the state is refreshed at once, so a lamp
        that went offline shows up as unavailable within seconds. After a
        reconnection a refresh is asked too (changes may have been missed);
        the lamp usually answers first with an info event, which brings the
        state and makes the refresh unnecessary.
        """
        self.update_interval = CONNECTED_SCAN_INTERVAL if connected else SCAN_INTERVAL
        if not connected or self._was_connected:
            self.hass.async_create_task(self.async_request_refresh())
        self._was_connected = True

    @callback
    def async_set_optimistic(self, update: dict[str, Any]) -> None:
        """Show the effect of a command before the lamp confirms it."""
        self.async_set_updated_data({**self.data, **update})

    async def async_command_done(self, update: dict[str, Any] | None = None) -> None:
        """Bring the state up to date after a command, with no extra request.

        ``update`` is what the command changed. While the WebSocket is
        connected the lamp pushes its new state by itself (or the next poll
        brings it); otherwise the state is refreshed.
        """
        if update:
            self.async_set_optimistic(update)
        if not self.websocket.connected:
            await self.async_request_refresh()

    @property
    def brightness_schedule(self) -> dict[str, Any] | None:
        """The scheduled brightness (firmware that has it), None otherwise."""
        schedule = self.data.get("brightnessSchedule")
        return schedule if isinstance(schedule, dict) else None

    async def async_set_brightness_schedule(self, **changes: Any) -> None:
        """Change part of the scheduled brightness (the rest is kept).

        ``changes`` uses the firmware's keys: ``enabled``, ``startTime``,
        ``endTime``, ``brightness``. The lamp needs all of them, and refuses
        identical start and end times.
        """
        current = self.brightness_schedule or {}
        schedule = {
            "enabled": bool(current.get("enabled", False)),
            "startTime": str(current.get("startTime", "22:00")),
            "endTime": str(current.get("endTime", "07:00")),
            "brightness": int(current.get("brightness", 20)),
            **changes,
        }
        if schedule["startTime"] == schedule["endTime"]:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="identical_times"
            )
        answer = await self.client.set_brightness_schedule(schedule)
        update = {
            key: answer[key]
            for key in ("baseBrightness", "brightness", "brightnessSchedule")
            if key in answer
        }
        self.async_set_optimistic(update or {"brightnessSchedule": schedule})

    async def async_activate_plugin(self, name: str) -> bool:
        """Activate a plugin by name; False if the lamp has no such plugin.

        Uses the known plugin ids, and sends nothing when the plugin is
        already active (known for sure while the WebSocket is connected).
        """
        plugin_id = next(
            (
                pid
                for pname, pid in self.plugins.items()
                if pname.lower() == name.lower()
            ),
            None,
        )
        if plugin_id is None:
            # The list may be older than the plugins of the lamp.
            return await self.client.set_plugin_by_name(name)
        if self.data.get("plugin") == plugin_id and self.websocket.connected:
            return True
        await self.client.set_plugin(plugin_id)
        self.async_set_optimistic({"plugin": plugin_id})
        return True

    @callback
    def async_subscribe_frames(
        self, listener: Callable[[bytes], None]
    ) -> Callable[[], None]:
        """Call ``listener`` with every frame; the lamp streams while asked.

        The first subscriber turns the live preview of the lamp on, the last
        one that leaves turns it off: the lamp only sends frames while a
        dashboard shows them. Returns the function that unsubscribes.
        """
        self._frame_listeners.append(listener)
        if len(self._frame_listeners) == 1:
            self.config_entry.async_create_task(
                self.hass, self.websocket.set_live_preview(enabled=True)
            )

        @callback
        def unsubscribe() -> None:
            self._frame_listeners.remove(listener)
            if not self._frame_listeners:
                self.config_entry.async_create_task(
                    self.hass, self.websocket.set_live_preview(enabled=False)
                )

        return unsubscribe

    @callback
    def async_handle_frame(self, frame: bytes) -> None:
        """A new frame of the display."""
        self.frame = frame
        for listener in list(self._frame_listeners):
            listener(frame)

    @property
    def card_state(self) -> dict[str, Any]:
        """What the dashboard card shows, from the state of the lamp."""
        data = self.data or {}
        return {
            "available": self.last_update_success,
            "power": data.get("power"),
            "brightness": data.get("brightness"),
            "base_brightness": data.get("baseBrightness"),
            "plugin": data.get("plugin"),
            "plugins": [
                {"id": plugin_id, "name": name}
                for name, plugin_id in self.plugins.items()
            ],
            "rotation": data.get("rotation", 0),
            "schedule_active": bool(data.get("scheduleActive")),
            "schedule": self.schedule,
            "brightness_schedule": self.brightness_schedule,
            "status": data.get("status"),
            "websocket": self.websocket.connected,
        }

    @callback
    def async_handle_push(self, payload: dict[str, Any]) -> None:
        """Merge a WebSocket info event into the state."""
        if payload.get("event") != "info":
            return
        frame = payload.get("data")
        if isinstance(frame, list) and len(frame) == FRAME_SIZE:
            try:
                self.async_handle_frame(bytes(frame))
            except (TypeError, ValueError):
                _LOGGER.debug("Ignoring display data that is not 256 bytes")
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


class IkeaObegransadFirmwareCoordinator(DataUpdateCoordinator[list[FirmwareRelease]]):
    """The published releases of the firmware (GitHub), newest first."""

    config_entry: IkeaObegransadLedConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: IkeaObegransadLedConfigEntry
    ) -> None:
        """Read the releases every FIRMWARE_SCAN_INTERVAL."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} firmware",
            update_interval=FIRMWARE_SCAN_INTERVAL,
        )

    async def _async_update_data(self) -> list[FirmwareRelease]:
        try:
            return await async_fetch_releases(async_get_clientsession(self.hass))
        except FirmwareError as err:
            raise UpdateFailed(str(err)) from err

    @property
    def latest(self) -> FirmwareRelease | None:
        """The newest release."""
        return self.data[0] if self.data else None
