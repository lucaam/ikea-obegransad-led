"""The IKEA OBEGRÄNSAD Led integration.

Controls an IKEA OBEGRÄNSAD wall lamp running the ph1p/ikea-led-obegraensad
firmware: the state is polled over REST and pushed over the WebSocket.
"""

import logging

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import IkeaObegransadLedApiClient, IkeaObegransadLedError
from .card import async_register_card
from .const import (
    CONF_WEATHER_LOCATION,
    DOMAIN,
    ENTRY_VERSION,
    LEGACY_CONF_HOST,
    LEGACY_CONF_WEATHER_LOCATION,
    PLATFORMS,
)
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .services import async_setup_services
from .websocket import IkeaObegransadWebSocket
from .ws_api import async_register_websocket_api

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:  # noqa: ARG001
    """Register what every lamp shares: actions, the card and its API."""
    async_setup_services(hass)
    async_register_websocket_api(hass)
    await async_register_card(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: IkeaObegransadLedConfigEntry
) -> bool:
    """Connect to a lamp.

    Returns True (not None): Home Assistant before 2026.11 reads any other
    value as a failed setup. A lamp that cannot be reached raises
    ConfigEntryNotReady (in the first refresh), so the setup is retried.
    """
    session = async_get_clientsession(hass)
    host: str = entry.data[CONF_HOST]
    client = IkeaObegransadLedApiClient(session, host)
    websocket = IkeaObegransadWebSocket(session, host)
    coordinator = IkeaObegransadLedDataUpdateCoordinator(hass, entry, client, websocket)
    await coordinator.async_config_entry_first_refresh()

    if weather_location := entry.data.get(CONF_WEATHER_LOCATION, "").strip():
        try:
            # Written only when it differs: the lamp saves it to its flash.
            await client.set_weather_location(weather_location)
        except IkeaObegransadLedError as err:
            _LOGGER.warning("Cannot set the weather location of %s: %s", host, err)
        else:
            coordinator.weather_location = weather_location

    entry.runtime_data = coordinator
    websocket.set_listener(coordinator.async_handle_push)
    websocket.set_connection_listener(coordinator.async_websocket_connection)
    websocket.set_frame_listener(coordinator.async_handle_frame)
    # Cancelled by Home Assistant when the entry is unloaded.
    entry.async_create_background_task(
        hass, websocket.listen_forever(), f"{DOMAIN} websocket {host}"
    )
    entry.async_on_unload(websocket.disconnect)
    # The firmware releases come from GitHub: the setup does not wait for them
    # (nor fails without internet).
    entry.async_create_background_task(
        hass, coordinator.firmware.async_refresh(), f"{DOMAIN} firmware {host}"
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def async_update_hardware() -> None:
        """Show the chip and the firmware of the lamp on its device."""
        running = coordinator.running_firmware
        if not running.chip:
            return
        registry = dr.async_get(hass)
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            if (device.hw_version, device.sw_version) != (
                running.chip,
                running.version,
            ):
                registry.async_update_device(
                    device.id, hw_version=running.chip, sw_version=running.version
                )

    entry.async_on_unload(coordinator.async_add_listener(async_update_hardware))
    entry.async_on_unload(
        coordinator.firmware.async_add_listener(async_update_hardware)
    )
    entry.async_on_unload(
        entry.add_update_listener(_async_options_updated)  # the board may change
    )
    return True


async def _async_options_updated(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
) -> None:
    """New options (board, OTA credentials): the entities read them again."""
    entry.runtime_data.async_update_listeners()
    entry.runtime_data.firmware.async_update_listeners()


async def async_unload_entry(
    hass: HomeAssistant, entry: IkeaObegransadLedConfigEntry
) -> bool:
    """Disconnect from a lamp."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(
    hass: HomeAssistant, entry: IkeaObegransadLedConfigEntry
) -> bool:
    """Migrate the entries of older versions.

    Version 1 stored the data under the labels of the setup form ("Hostname
    or IP", "Weather Location", plus an unused "DDP"): version 2 uses the
    keys `host` and `weather_location`.
    """
    if entry.version > ENTRY_VERSION:
        # Created by a newer version of the integration (a downgrade). Home
        # Assistant 2026 refuses those itself; 2024.12 asks here.
        return False
    if entry.version == 1:
        host = entry.data.get(LEGACY_CONF_HOST, entry.data.get(CONF_HOST))
        if not host:
            _LOGGER.error("Cannot migrate %s: it has no host", entry.title)
            return False
        data = {
            CONF_HOST: str(host).strip(),
            CONF_WEATHER_LOCATION: str(
                entry.data.get(
                    LEGACY_CONF_WEATHER_LOCATION,
                    entry.data.get(CONF_WEATHER_LOCATION, ""),
                )
            ).strip(),
        }
        hass.config_entries.async_update_entry(entry, data=data, version=2)
        _LOGGER.debug("Migrated %s to version 2", entry.title)
    return True
