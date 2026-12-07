"""The IKEA OBEGRÄNSAD Led integration.

Controls an IKEA OBEGRÄNSAD wall lamp running the ph1p/ikea-led-obegraensad
firmware: the state is polled over REST and pushed over the WebSocket.
"""

import logging

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import IkeaObegransadLedApiClient, IkeaObegransadLedError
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

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:  # noqa: ARG001
    """Register the service actions (shared by every lamp)."""
    async_setup_services(hass)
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
            await client.set_weather_location(weather_location)
        except IkeaObegransadLedError as err:
            _LOGGER.warning("Cannot set the weather location of %s: %s", host, err)
        else:
            coordinator.weather_location = weather_location

    entry.runtime_data = coordinator
    websocket.set_listener(coordinator.async_handle_push)
    # Cancelled by Home Assistant when the entry is unloaded.
    entry.async_create_background_task(
        hass, websocket.listen_forever(), f"{DOMAIN} websocket {host}"
    )
    entry.async_on_unload(websocket.disconnect)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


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
