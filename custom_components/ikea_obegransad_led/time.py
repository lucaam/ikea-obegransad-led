"""Times: when the scheduled brightness starts and ends."""

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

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
    """Add the times (firmware with the scheduled brightness)."""
    coordinator = entry.runtime_data
    if coordinator.brightness_schedule is not None:
        async_add_entities(
            IkeaObegransadScheduledBrightnessTime(coordinator, key, field)
            for key, field in (
                ("scheduled_brightness_start", "startTime"),
                ("scheduled_brightness_end", "endTime"),
            )
        )


class IkeaObegransadScheduledBrightnessTime(IkeaObegransadLedEntity, TimeEntity):
    """A time of the scheduled brightness (HH:MM, every day)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: IkeaObegransadLedDataUpdateCoordinator,
        key: str,
        field: str,
    ) -> None:
        """Create the time ``field`` (``startTime`` or ``endTime``)."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._field = field

    @property
    def native_value(self) -> time | None:
        """The time."""
        text = (self.coordinator.brightness_schedule or {}).get(self._field)
        try:
            return time.fromisoformat(str(text))
        except ValueError:
            return None

    @raise_on_error
    async def async_set_value(self, value: time) -> None:
        """Change the time."""
        await self.coordinator.async_set_brightness_schedule(
            **{self._field: value.strftime("%H:%M")}
        )
