"""Switches: the plugin schedule and the scheduled brightness."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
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
    """Add the switches (the scheduled brightness on firmware that has it)."""
    coordinator = entry.runtime_data
    entities: list[SwitchEntity] = [IkeaObegransadScheduleSwitch(coordinator)]
    if coordinator.brightness_schedule is not None:
        entities.append(IkeaObegransadScheduledBrightnessSwitch(coordinator))
    async_add_entities(entities)


class IkeaObegransadScheduleSwitch(IkeaObegransadLedEntity, SwitchEntity):
    """Runs the plugin schedule (set by the set_schedule action)."""

    _attr_translation_key = "schedule"

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the switch."""
        super().__init__(coordinator, "schedule")

    @property
    def is_on(self) -> bool:
        """Whether the schedule runs."""
        return bool(self.coordinator.data.get("scheduleActive"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The schedule and its length."""
        schedule = self.coordinator.schedule
        return {"schedule": schedule, "schedule_count": len(schedule)}

    @raise_on_error
    async def async_turn_on(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Start the schedule."""
        if not self.coordinator.schedule:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="schedule_empty"
            )
        await self.coordinator.client.start_schedule()
        await self.coordinator.async_command_done({"scheduleActive": True})

    @raise_on_error
    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Stop the schedule."""
        if self.coordinator.schedule:
            # The lamp answers 404 when it has no schedule to stop.
            await self.coordinator.client.stop_schedule()
        await self.coordinator.async_command_done({"scheduleActive": False})


class IkeaObegransadScheduledBrightnessSwitch(IkeaObegransadLedEntity, SwitchEntity):
    """Dims the display every day between two times."""

    _attr_translation_key = "scheduled_brightness"

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the switch."""
        super().__init__(coordinator, "scheduled_brightness")

    @property
    def is_on(self) -> bool:
        """Whether the scheduled brightness is enabled."""
        return bool((self.coordinator.brightness_schedule or {}).get("enabled"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The times, the brightness, and whether it dims the display now."""
        schedule = self.coordinator.brightness_schedule or {}
        return {
            "start_time": schedule.get("startTime"),
            "end_time": schedule.get("endTime"),
            "brightness": schedule.get("brightness"),
            "active": schedule.get("active"),
        }

    @raise_on_error
    async def async_turn_on(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Enable the scheduled brightness."""
        await self.coordinator.async_set_brightness_schedule(enabled=True)

    @raise_on_error
    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Disable the scheduled brightness."""
        await self.coordinator.async_set_brightness_schedule(enabled=False)
