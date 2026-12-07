"""The LED matrix as a light: on/off, brightness, plugins as effects."""

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_EFFECTS, DOMAIN, STATUSES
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
    """Add the light of the lamp."""
    async_add_entities([IkeaObegransadLedLight(entry.runtime_data)])


class IkeaObegransadLedLight(IkeaObegransadLedEntity, LightEntity):
    """The display of the lamp."""

    # The light is the device itself: it takes the name of the device.
    _attr_name = None
    _attr_translation_key = "matrix"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}  # noqa: RUF012
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Use the entry id as unique id (as every version did)."""
        super().__init__(coordinator, None)
        # Brightness to restore when the light is turned on without one, on
        # firmware that has no power switch (off means brightness 0 there).
        self._last_brightness = coordinator.brightness or FULL_BRIGHTNESS

    @property
    def is_on(self) -> bool:
        """Whether the display is on."""
        return self.coordinator.is_on

    @property
    def brightness(self) -> int:
        """Brightness (0-255)."""
        return self.coordinator.brightness

    @property
    def effect(self) -> str | None:
        """The active plugin."""
        return self.coordinator.active_plugin_name

    @property
    def effect_list(self) -> list[str]:
        """The plugins of the lamp."""
        return list(self.coordinator.plugins) or DEFAULT_EFFECTS

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Rotation, schedule and matrix details."""
        data = self.coordinator.data
        status = data.get("status")
        if isinstance(status, int) and 0 <= status < len(STATUSES):
            status = STATUSES[status].upper()
        return {
            "rotation": data.get("rotation", 0),
            "persist_plugin": data.get("persist-plugin"),
            "schedule_active": bool(data.get("scheduleActive")),
            "schedule": self.coordinator.schedule,
            "base_brightness": data.get("baseBrightness"),
            "rows": data.get("rows", 16),
            "cols": data.get("cols", 16),
            "status": status,
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.brightness:
            self._last_brightness = self.coordinator.brightness
        super()._handle_coordinator_update()

    @raise_on_error
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on, optionally with a brightness and/or a plugin."""
        client = self.coordinator.client
        changed: dict[str, Any] = {}
        if (effect := kwargs.get(ATTR_EFFECT)) is not None:
            plugin_id = self.coordinator.plugins.get(effect)
            if plugin_id is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unknown_effect",
                    translation_placeholders={"effect": effect},
                )
            await client.set_plugin(plugin_id)
            changed["plugin"] = plugin_id
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness is None and not self.coordinator.brightness:
            brightness = self._last_brightness
        if brightness is not None:
            await client.set_brightness(brightness)
            changed |= {"brightness": brightness, "baseBrightness": brightness}
        if self.coordinator.supports_power and not self.coordinator.data["power"]:
            await client.set_power(on=True)
            changed["power"] = True
        await self.coordinator.async_command_done(changed)

    @raise_on_error
    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ARG002
        """Turn off: power off the display, or brightness 0 on old firmware."""
        if self.coordinator.supports_power:
            await self.coordinator.client.set_power(on=False)
            changed: dict[str, Any] = {"power": False}
        else:
            await self.coordinator.client.set_brightness(0)
            changed = {"brightness": 0, "baseBrightness": 0}
        await self.coordinator.async_command_done(changed)
