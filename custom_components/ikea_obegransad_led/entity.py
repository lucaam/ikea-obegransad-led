"""Base entity of the IKEA OBEGRÄNSAD Led integration."""

from collections.abc import Awaitable, Callable, Coroutine
from functools import wraps
from typing import Any, Concatenate

from homeassistant.const import CONF_HOST
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import IkeaObegransadLedError
from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER, MODEL
from .coordinator import IkeaObegransadLedDataUpdateCoordinator


class IkeaObegransadLedEntity(
    CoordinatorEntity[IkeaObegransadLedDataUpdateCoordinator]
):
    """An entity of the lamp's device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: IkeaObegransadLedDataUpdateCoordinator, key: str | None
    ) -> None:
        """Name the entity ``<entry id>_<key>`` (the entry id without key)."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}" if key else entry.entry_id
        mac = (coordinator.data or {}).get("macAddress")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(mac))} if mac else set(),
            name=DEFAULT_NAME,
            manufacturer=MANUFACTURER,
            model=MODEL,
            # The firmware of the lamp, when it is an official build.
            sw_version=coordinator.running_firmware.version,
            hw_version=coordinator.running_firmware.chip,
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )


def raise_on_error[E: IkeaObegransadLedEntity, **P, R](
    func: Callable[Concatenate[E, P], Awaitable[R]],
) -> Callable[Concatenate[E, P], Coroutine[Any, Any, R]]:
    """Report a failed request to the lamp as a Home Assistant error."""

    @wraps(func)
    async def wrapper(self: E, *args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await func(self, *args, **kwargs)
        except IkeaObegransadLedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={"error": str(err)},
            ) from err

    return wrapper
