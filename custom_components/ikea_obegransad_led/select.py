"""Select: the active plugin."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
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
    """Add the plugin select of the lamp."""
    async_add_entities([IkeaObegransadPluginSelect(entry.runtime_data)])


class IkeaObegransadPluginSelect(IkeaObegransadLedEntity, SelectEntity):
    """Choose the active plugin."""

    _attr_translation_key = "plugin"

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the select."""
        super().__init__(coordinator, "plugin_select")

    @property
    def options(self) -> list[str]:
        """The plugins of the lamp."""
        return list(self.coordinator.plugins)

    @property
    def current_option(self) -> str | None:
        """The active plugin."""
        return self.coordinator.active_plugin_name

    @raise_on_error
    async def async_select_option(self, option: str) -> None:
        """Activate a plugin."""
        plugin_id = self.coordinator.plugins.get(option)
        if plugin_id is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_effect",
                translation_placeholders={"effect": option},
            )
        await self.coordinator.client.set_plugin(plugin_id)
        await self.coordinator.async_command_done({"plugin": plugin_id})
