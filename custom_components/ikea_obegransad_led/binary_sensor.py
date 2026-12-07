"""Binary sensor: whether the plugin schedule runs."""

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the binary sensors of the lamp."""
    async_add_entities([IkeaObegransadScheduleSensor(entry.runtime_data)])


class IkeaObegransadScheduleSensor(IkeaObegransadLedEntity, BinarySensorEntity):
    """On while the plugin schedule runs."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_translation_key = "schedule_active"
    # The schedule switch has the same state: new installations skip this.
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the sensor."""
        super().__init__(coordinator, "schedule_active")

    @property
    def is_on(self) -> bool:
        """Whether the schedule runs."""
        return bool(self.coordinator.data.get("scheduleActive"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The schedule and its length."""
        schedule = self.coordinator.schedule
        return {"schedule": schedule, "schedule_count": len(schedule)}
