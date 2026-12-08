"""The dashboard card: served by Home Assistant, loaded on every dashboard.

The card (``frontend/ikea-obegransad-card.js``, built from ``card/`` in the
repository) comes with the integration: nothing else to install. Its URL
carries a hash of the file, so browsers load a new version after an update.
"""

import hashlib
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_FILE = Path(__file__).parent / "frontend" / "ikea-obegransad-card.js"
CARD_URL = f"/{DOMAIN}/ikea-obegransad-card.js"


def _file_hash(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except FileNotFoundError:
        return None


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and add it to the dashboards (needs http and frontend)."""
    if hass.http is None or "frontend" not in hass.config.components:
        _LOGGER.debug("No frontend: the dashboard card is not registered")
        return
    # Imported here: the frontend integration may not be installed at all.
    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415
    from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415

    card_file = CARD_FILE
    version = await hass.async_add_executor_job(_file_hash, card_file)
    if version is None:
        # A copy of the repository: the release zip has the built card.
        _LOGGER.warning(
            "No dashboard card: %s is missing (build it with npm run card:build)",
            card_file,
        )
        return
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(card_file), cache_headers=True)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")
