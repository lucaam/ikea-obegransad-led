"""Camera: a preview of the 16x16 LED matrix (a JPEG of /api/data)."""

import logging
from io import BytesIO
from math import isqrt

from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from PIL import Image

from .api import DISPLAY_PIXELS, IkeaObegransadLedError
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)
from .entity import IkeaObegransadLedEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0
#: Size of one LED in the preview, in pixels (16x16 LEDs: 256x256 pixels).
SCALE = 16


def render_display(data: bytes) -> bytes:
    """A JPEG of the raw display (one brightness byte per pixel)."""
    side = isqrt(DISPLAY_PIXELS)
    pixels = data[:DISPLAY_PIXELS].ljust(DISPLAY_PIXELS, b"\x00")
    image = Image.frombytes("L", (side, side), pixels)
    image = image.resize((side * SCALE, side * SCALE), Image.Resampling.NEAREST)
    output = BytesIO()
    image.save(output, format="JPEG", quality=95)
    return output.getvalue()


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: IkeaObegransadLedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the screen preview of the lamp."""
    async_add_entities([IkeaObegransadScreenCamera(entry.runtime_data)])


class IkeaObegransadScreenCamera(IkeaObegransadLedEntity, Camera):
    """What the display shows."""

    _attr_translation_key = "screen"

    def __init__(self, coordinator: IkeaObegransadLedDataUpdateCoordinator) -> None:
        """Create the camera."""
        super().__init__(coordinator, "screen_camera")
        # CoordinatorEntity does not chain __init__: set up the camera part
        # (access tokens, stream) explicitly.
        Camera.__init__(self)

    async def async_camera_image(
        self,
        width: int | None = None,  # noqa: ARG002
        height: int | None = None,  # noqa: ARG002
    ) -> bytes | None:
        """The current content of the display."""
        try:
            data = await self.coordinator.client.get_display_data()
        except IkeaObegransadLedError as err:
            _LOGGER.debug("Cannot read the display: %s", err)
            return None
        if len(data) != DISPLAY_PIXELS:
            _LOGGER.debug(
                "The display data has %d bytes instead of %d", len(data), DISPLAY_PIXELS
            )
        return await self.hass.async_add_executor_job(render_display, data)
