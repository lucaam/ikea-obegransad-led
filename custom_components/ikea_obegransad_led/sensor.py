"""Sensors: rotation, brightness, plugin, status, schedule and diagnostics."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import STATUSES
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity

PARALLEL_UPDATES = 0

ROTATIONS = {0: "0°", 1: "90°", 2: "180°", 3: "270°"}


def _status(coordinator: IkeaObegransadLedDataUpdateCoordinator) -> str | None:
    """The status as a name: the firmware sends its enum index."""
    status = coordinator.data.get("status")
    if isinstance(status, int) and 0 <= status < len(STATUSES):
        return STATUSES[status]
    if isinstance(status, str) and status.lower() in STATUSES:
        return status.lower()
    return None


@dataclass(frozen=True, kw_only=True)
class IkeaObegransadLedSensorEntityDescription(SensorEntityDescription):
    """A sensor and how it reads the state of the lamp."""

    value_fn: Callable[[IkeaObegransadLedDataUpdateCoordinator], Any]
    attributes_fn: (
        Callable[[IkeaObegransadLedDataUpdateCoordinator], dict[str, Any]] | None
    ) = None


def _info(key: str) -> Callable[[IkeaObegransadLedDataUpdateCoordinator], Any]:
    return lambda coordinator: coordinator.data.get(key)


def _chip_attributes(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
) -> dict[str, Any]:
    running = coordinator.running_firmware
    metadata = coordinator.ota_metadata or {}
    return {
        "chip_family": metadata.get("hw"),
        "board": running.board,
        "board_source": running.board_source,
        "firmware_version": running.version,
        "firmware_size": metadata.get("fwu"),
        "firmware_space": metadata.get("fwa"),
    }


# The keys are part of the unique ids: never rename them.
SENSORS: tuple[IkeaObegransadLedSensorEntityDescription, ...] = (
    IkeaObegransadLedSensorEntityDescription(
        key="rotation",
        translation_key="rotation",
        value_fn=lambda c: ROTATIONS.get(c.data.get("rotation")),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="brightness",
        translation_key="brightness",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: round(c.brightness * 100 / 255),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="active_plugin",
        translation_key="active_plugin",
        value_fn=lambda c: c.active_plugin_name,
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=list(STATUSES),
        value_fn=_status,
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="schedule_count",
        translation_key="schedule_count",
        native_unit_of_measurement="items",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: len(c.schedule),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="weather_location",
        translation_key="weather_location",
        value_fn=lambda c: c.weather_location or None,
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="wifi_signal",
        translation_key="wifi_signal",
        # A new value at every poll: enable it when you need it.
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_info("rssi"),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="uptime",
        translation_key="uptime",
        # A new value at every poll: enable it when you need it.
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_info("uptime"),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="free_memory",
        translation_key="free_memory",
        # A new value at every poll: enable it when you need it.
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_info("freeHeap"),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="ip_address",
        translation_key="ip_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_info("ipAddress"),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="mac_address",
        translation_key="mac_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_info("macAddress"),
    ),
    IkeaObegransadLedSensorEntityDescription(
        key="chip",
        translation_key="chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: c.running_firmware.chip,
        attributes_fn=_chip_attributes,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the sensors of the lamp."""
    async_add_entities(
        IkeaObegransadLedSensor(entry.runtime_data, description)
        for description in SENSORS
    )


class IkeaObegransadLedSensor(IkeaObegransadLedEntity, SensorEntity):
    """A value read from the state of the lamp."""

    entity_description: IkeaObegransadLedSensorEntityDescription

    def __init__(
        self,
        coordinator: IkeaObegransadLedDataUpdateCoordinator,
        description: IkeaObegransadLedSensorEntityDescription,
    ) -> None:
        """Create the sensor of ``description``."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        """The chip also changes with the releases (which name the board)."""
        await super().async_added_to_hass()
        if self.entity_description.attributes_fn is not None:
            self.async_on_remove(
                self.coordinator.firmware.async_add_listener(
                    self._handle_coordinator_update
                )
            )

    @property
    def native_value(self) -> Any:
        """The value of the sensor."""
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Details of the value, for the sensors that have them."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator)
