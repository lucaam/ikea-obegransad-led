"""Number: the brightness of the scheduled brightness."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity, raise_on_error

PARALLEL_UPDATES = 1
FULL_BRIGHTNESS = 255


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the number (firmware with the scheduled brightness)."""
    coordinator = entry.runtime_data
    if coordinator.brightness_schedule is not None:
        async_add_entities([IkeaObegransadScheduledBrightnessLevel(coordinator)])


class IkeaObegransadScheduledBrightnessLevel(IkeaObegransadLedEntity, NumberEntity):
    """The brightness the display is dimmed to, in percent."""

    _attr_translation_key = "scheduled_brightness_level"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the number."""
        super().__init__(coordinator, "scheduled_brightness_level")

    @property
    def native_value(self) -> int | None:
        """The scheduled brightness, in percent."""
        value = (self.coordinator.brightness_schedule or {}).get("brightness")
        return round(value * 100 / FULL_BRIGHTNESS) if isinstance(value, int) else None

    @raise_on_error
    async def async_set_native_value(self, value: float) -> None:
        """Change the scheduled brightness."""
        await self.coordinator.async_set_brightness_schedule(
            brightness=round(value * FULL_BRIGHTNESS / 100)
        )
