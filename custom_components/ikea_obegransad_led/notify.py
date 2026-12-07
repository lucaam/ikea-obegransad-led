"""Notify: show a notification on the display (action notify.send_message)."""

from homeassistant.components.notify import NotifyEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import MESSAGE_PLUGIN
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity, raise_on_error

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the notify entity of the lamp."""
    async_add_entities([IkeaObegransadLedNotify(entry.runtime_data)])


class IkeaObegransadLedNotify(IkeaObegransadLedEntity, NotifyEntity):
    """Scroll notifications over the display (title and message)."""

    _attr_translation_key = "message"

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the notify entity."""
        super().__init__(coordinator, "notify")

    @raise_on_error
    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Show ``title: message`` once, over the message plugin."""
        text = f"{title}: {message}" if title else message
        await self.coordinator.client.set_plugin_by_name(MESSAGE_PLUGIN)
        await self.coordinator.client.send_message(text=text)
