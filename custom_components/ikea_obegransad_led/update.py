"""Update: install the official firmware releases over the air (ESP32)."""

import asyncio
import logging
from typing import Any, NoReturn

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import IkeaObegransadLedAuthError, IkeaObegransadLedError
from .const import (
    CONF_OTA_PASSWORD,
    CONF_OTA_USERNAME,
    DEFAULT_OTA_PASSWORD,
    DEFAULT_OTA_USERNAME,
    DOMAIN,
)
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity
from .firmware import (
    BOARDS,
    FIRMWARE_REPOSITORY,
    FirmwareError,
    async_download,
    check_image,
)

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1
#: After the upload the lamp restarts: how long to wait for it, and how often
#: to ask.
RESTART_TIMEOUT = 120
RESTART_POLL = 3
#: Shown as the installed version of a build that is not an official one.
UNKNOWN_VERSION = "unknown"


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the firmware update of the lamp (not for ESP8266 boards)."""
    coordinator = entry.runtime_data
    if (coordinator.ota_metadata or {}).get("hw") == "ESP8266":
        return
    async_add_entities([IkeaObegransadFirmwareUpdate(coordinator)])


def _fail(key: str, **placeholders: str) -> NoReturn:
    """Raise the translated error ``key`` (the install failed)."""
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _refuse(key: str, **placeholders: str) -> NoReturn:
    """Raise the translated error ``key`` (the install cannot be done)."""
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


class IkeaObegransadFirmwareUpdate(IkeaObegransadLedEntity, UpdateEntity):
    """The firmware of the lamp and its latest official release."""

    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_translation_key = "firmware"
    _attr_title = FIRMWARE_REPOSITORY
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the update entity."""
        super().__init__(coordinator, "firmware")
        self._attr_in_progress = False

    async def async_added_to_hass(self) -> None:
        """Follow the releases as well as the lamp."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.firmware.async_add_listener(
                self._handle_coordinator_update
            )
        )

    @property
    def installed_version(self) -> str | None:
        """The official release the lamp runs (``unknown`` for other builds).

        None (no update offered) until the releases are read, and while
        neither the firmware nor the options tell the board.
        """
        if self.coordinator.firmware.data is None:
            return None
        running = self.coordinator.running_firmware
        if running.version:
            return running.version
        if running.board is None and not self.coordinator.ota_metadata:
            return None
        return UNKNOWN_VERSION

    @property
    def latest_version(self) -> str | None:
        """The newest official release."""
        latest = self.coordinator.firmware.latest
        return latest.version if latest else None

    @property
    def release_url(self) -> str | None:
        """The page of the newest release."""
        latest = self.coordinator.firmware.latest
        return latest.url if latest else None

    @property
    def release_summary(self) -> str | None:
        """What installing does, when it cannot or should not be done."""
        running = self.coordinator.running_firmware
        if running.board is None:
            return "Choose the board of the lamp in the options of the integration."
        if not BOARDS[running.board].updatable:
            return "ESP8266: the official builds have no Wi-Fi settings, update by USB."
        if running.version is None:
            return (
                "The lamp runs another build: the official one replaces its "
                "compiled-in settings (OTA password, static IP, pins)."
            )
        return None

    async def async_release_notes(self) -> str | None:
        """The notes of the newest release."""
        latest = self.coordinator.firmware.latest
        return latest.notes if latest else None

    @callback
    def _set_progress(self, in_progress: bool) -> None:  # noqa: FBT001
        self._attr_in_progress = in_progress
        self.async_write_ha_state()

    async def async_install(
        self,
        version: str | None,  # noqa: ARG002
        backup: bool,  # noqa: ARG002, FBT001
        **kwargs: Any,  # noqa: ARG002
    ) -> None:
        """Download the build of the board and flash it over the air."""
        coordinator = self.coordinator
        latest = coordinator.firmware.latest
        if latest is None:
            _fail("firmware_releases_unavailable")
        board_key = coordinator.running_firmware.board
        if board_key is None:
            _refuse("board_unknown")
        board = BOARDS[board_key]
        if not board.updatable:
            _refuse("board_not_updatable", board=board_key)
        asset = latest.assets.get(board_key)
        if asset is None:
            _fail("firmware_not_found", board=board_key, version=latest.version)
        space = (coordinator.ota_metadata or {}).get("fwa")
        if isinstance(space, int) and space and asset.size > space:
            _fail("firmware_too_large", size=str(asset.size), space=str(space))
        options = coordinator.config_entry.options
        self._set_progress(in_progress=True)
        try:
            firmware = await async_download(async_get_clientsession(self.hass), asset)
            check_image(firmware, board)
            _LOGGER.info(
                "Installing %s %s on %s",
                board_key,
                latest.version,
                coordinator.client.host,
            )
            await coordinator.client.upload_firmware(
                firmware,
                username=options.get(CONF_OTA_USERNAME, DEFAULT_OTA_USERNAME),
                password=options.get(CONF_OTA_PASSWORD, DEFAULT_OTA_PASSWORD),
            )
            await self._async_wait_for_restart(len(firmware))
        except IkeaObegransadLedAuthError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="ota_auth_failed"
            ) from err
        except (FirmwareError, IkeaObegransadLedError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="firmware_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        finally:
            self._set_progress(in_progress=False)

    async def _async_wait_for_restart(self, size: int) -> None:
        """Wait until the lamp answers again, restarted with the new firmware.

        It restarts on its own after the upload. Restarted: it stopped
        answering for a while, or reports the size of the new firmware, or
        its uptime went back.
        """
        client = self.coordinator.client
        before = self.coordinator.data.get("uptime")
        went_down = False
        loop = asyncio.get_running_loop()
        deadline = loop.time() + RESTART_TIMEOUT
        while loop.time() < deadline:
            await asyncio.sleep(RESTART_POLL)
            try:
                info = await client.get_info()
                metadata = await client.get_ota_metadata()
            except IkeaObegransadLedError:
                went_down = True
                continue
            uptime = info.get("uptime")
            if not (
                went_down
                or (metadata is not None and metadata.get("fwu") == size)
                or (
                    isinstance(before, int)
                    and isinstance(uptime, int)
                    and uptime < before
                )
            ):
                continue  # not restarted yet
            if metadata is not None:
                self.coordinator.ota_metadata = metadata
            await self.coordinator.async_refresh()
            return
        msg = f"the lamp did not come back within {RESTART_TIMEOUT} s"
        raise FirmwareError(msg)
