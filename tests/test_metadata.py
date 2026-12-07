"""The files Home Assistant, HACS and the Marketplace read agree with the code.

hassfest and the HACS action check their schemas in CI; these tests check
what they do not: that services, translations, icons, the brand images and
the versions are consistent with each other.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from PIL import Image

from custom_components.ikea_obegransad_led import const
from custom_components.ikea_obegransad_led.button import BUTTONS
from custom_components.ikea_obegransad_led.sensor import SENSORS
from custom_components.ikea_obegransad_led.services import SERVICES

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / const.DOMAIN
TRANSLATIONS = COMPONENT / "translations"
#: Keys of hacs.json (HACS_MANIFEST_JSON_SCHEMA of HACS, extra keys refused).
HACS_KEYS = {
    "content_in_root",
    "country",
    "filename",
    "hacs",
    "hide_default_branch",
    "homeassistant",
    "persistent_directory",
    "render_readme",
    "zip_release",
    "name",
}
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _leaves(node: dict[str, Any], path: str = "") -> dict[str, str]:
    leaves = {}
    for key, value in node.items():
        here = f"{path}.{key}" if path else key
        if isinstance(value, dict):
            leaves.update(_leaves(value, here))
        else:
            leaves[here] = value
    return leaves


EN = _json(TRANSLATIONS / "en.json")
ICONS = _json(COMPONENT / "icons.json")
SERVICES_YAML = yaml.safe_load((COMPONENT / "services.yaml").read_text("utf-8"))


def test_manifest() -> None:
    manifest = _json(COMPONENT / "manifest.json")

    # hassfest: domain and name first, then the other keys sorted.
    keys = list(manifest)
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])
    assert manifest["domain"] == const.DOMAIN
    assert manifest["name"] == const.NAME
    # The release workflow writes the version: the repository keeps 0.0.0.
    assert manifest["version"] == const.VERSION == "0.0.0"
    # aiohttp and Pillow come with Home Assistant.
    assert manifest["requirements"] == []
    assert manifest["issue_tracker"].startswith("https://github.com/")


def test_hacs_json() -> None:
    hacs = _json(ROOT / "hacs.json")

    assert set(hacs) <= HACS_KEYS
    assert hacs["name"] == const.NAME
    assert hacs["zip_release"] is True
    assert hacs["filename"].endswith(".zip")


def test_minimum_home_assistant_is_tested() -> None:
    minimum = _json(ROOT / "hacs.json")["homeassistant"]
    pinned = re.search(
        r"homeassistant==(\d+\.\d+)\.\d+",
        (ROOT / "requirements-test-min.txt").read_text(encoding="utf-8"),
    )

    assert pinned is not None
    assert minimum == f"{pinned[1]}.0"


def test_services_are_described_translated_and_have_icons() -> None:
    names = set(SERVICES)

    assert set(SERVICES_YAML) == names
    assert set(EN["services"]) == names
    assert set(ICONS["services"]) == names
    for name, service in SERVICES_YAML.items():
        fields = set(service.get("fields", {}))
        assert fields == set(EN["services"][name].get("fields", {})), name
        # Every action can name its lamp.
        assert const.ATTR_CONFIG_ENTRY_ID in fields, name


def test_entities_are_translated_and_have_icons() -> None:
    translated = {
        (platform, key) for platform, keys in EN["entity"].items() for key in keys
    }
    with_icons = {
        (platform, key) for platform, keys in ICONS["entity"].items() for key in keys
    }
    used = {("sensor", d.translation_key) for d in SENSORS} | {
        ("button", d.translation_key) for d in BUTTONS
    }

    assert used <= translated
    assert translated <= with_icons
    # The light takes the name of the device: it only has icons.
    assert with_icons - translated == {("light", "matrix")}
    assert set(EN["entity"]["sensor"]["status"]["state"]) == set(const.STATUSES)


@pytest.mark.parametrize(
    "path",
    sorted(p for p in TRANSLATIONS.glob("*.json") if p.name != "en.json"),
    ids=lambda p: p.name,
)
def test_translations_match_english(path: Path) -> None:
    english = _leaves(EN)
    other = _leaves(_json(path))

    assert set(other) == set(english)
    for key, text in english.items():
        assert set(PLACEHOLDER.findall(other[key])) == set(PLACEHOLDER.findall(text)), (
            key
        )


@pytest.mark.parametrize(("name", "size"), [("icon.png", 256), ("icon@2x.png", 512)])
def test_brand_images(name: str, size: int) -> None:
    with Image.open(COMPONENT / "brand" / name) as image:
        assert image.format == "PNG"
        assert image.size == (size, size)
        assert image.mode == "RGBA"
        # Transparent around the rounded panel.
        assert image.getpixel((0, 0))[3] == 0


def test_ruff_is_pinned_once() -> None:
    hooks = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text("utf-8"))
    rev = next(
        repo["rev"]
        for repo in hooks["repos"]
        if repo["repo"] == "https://github.com/astral-sh/ruff-pre-commit"
    )
    pinned = re.search(
        r"^ruff==(\S+)$",
        (ROOT / "requirements-lint.txt").read_text(encoding="utf-8"),
        re.MULTILINE,
    )

    assert pinned is not None
    assert rev == f"v{pinned[1]}"
