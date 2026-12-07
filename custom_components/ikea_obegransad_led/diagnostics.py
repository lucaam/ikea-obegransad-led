"""Diagnostics of a config entry (network details redacted)."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .const import CONF_WEATHER_LOCATION
from .coordinator import IkeaObegransadLedConfigEntry

TO_REDACT = {CONF_HOST, CONF_WEATHER_LOCATION, "ipAddress", "macAddress"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
) -> dict[str, Any]:
    """The entry, the last state of the lamp and the WebSocket status."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "version": entry.version,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
        },
        "info": async_redact_data(coordinator.data, TO_REDACT),
        "weather_location_set": bool(coordinator.weather_location),
        "websocket_connected": coordinator.websocket.connected,
        "last_update_success": coordinator.last_update_success,
    }
