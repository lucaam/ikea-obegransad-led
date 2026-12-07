"""Buttons: rotate, persist the plugin, schedule and storage commands."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DIRECTION_LEFT, DIRECTION_RIGHT
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity, raise_on_error

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class IkeaObegransadLedButtonEntityDescription(ButtonEntityDescription):
    """A button and what pressing it does."""

    press_fn: Callable[[IkeaObegransadLedDataUpdateCoordinator], Awaitable[None]]
    #: Bring the state up to date afterwards (the WebSocket commands push it).
    refresh: bool = True


# The keys are part of the unique ids: never rename them.
BUTTONS: tuple[IkeaObegransadLedButtonEntityDescription, ...] = (
    IkeaObegransadLedButtonEntityDescription(
        key="rotate_right",
        translation_key="rotate_right",
        press_fn=lambda c: c.async_websocket_command(
            c.websocket.rotate_display(DIRECTION_RIGHT)
        ),
        refresh=False,
    ),
    IkeaObegransadLedButtonEntityDescription(
        key="rotate_left",
        translation_key="rotate_left",
        press_fn=lambda c: c.async_websocket_command(
            c.websocket.rotate_display(DIRECTION_LEFT)
        ),
        refresh=False,
    ),
    IkeaObegransadLedButtonEntityDescription(
        key="persist_plugin",
        translation_key="persist_plugin",
        press_fn=lambda c: c.async_websocket_command(c.websocket.persist_plugin()),
        refresh=False,
    ),
    IkeaObegransadLedButtonEntityDescription(
        key="clear_storage",
        translation_key="clear_storage",
        entity_category=EntityCategory.DIAGNOSTIC,
        press_fn=lambda c: c.client.clear_storage(),
    ),
    IkeaObegransadLedButtonEntityDescription(
        key="start_schedule",
        translation_key="start_schedule",
        # Replaced by the schedule switch on new installations.
        entity_registry_enabled_default=False,
        press_fn=lambda c: c.client.start_schedule(),
    ),
    IkeaObegransadLedButtonEntityDescription(
        key="stop_schedule",
        translation_key="stop_schedule",
        # Replaced by the schedule switch on new installations.
        entity_registry_enabled_default=False,
        press_fn=lambda c: c.client.stop_schedule(),
    ),
    IkeaObegransadLedButtonEntityDescription(
        key="clear_schedule",
        translation_key="clear_schedule",
        press_fn=lambda c: c.client.clear_schedule(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the buttons of the lamp."""
    async_add_entities(
        IkeaObegransadLedButton(entry.runtime_data, description)
        for description in BUTTONS
    )


class IkeaObegransadLedButton(IkeaObegransadLedEntity, ButtonEntity):
    """A command of the lamp."""

    entity_description: IkeaObegransadLedButtonEntityDescription

    def __init__(
        self,
        coordinator: IkeaObegransadLedDataUpdateCoordinator,
        description: IkeaObegransadLedButtonEntityDescription,
    ) -> None:
        """Create the button of ``description``."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @raise_on_error
    async def async_press(self) -> None:
        """Send the command."""
        await self.entity_description.press_fn(self.coordinator)
        if self.entity_description.refresh:
            await self.coordinator.async_command_done()
