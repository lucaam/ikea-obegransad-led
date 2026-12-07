"""Releases of the ikea-led-obegraensad firmware and which one a lamp runs.

The firmware does not report its version nor its board. ElegantOTA reports
the chip family and the size of the running firmware (``/ota/metadata``):
every official build of every board has its own size, so that size names
the board and the version of a lamp running an official build.
"""

import hashlib
import logging
from dataclasses import dataclass
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

FIRMWARE_REPOSITORY = "ph1p/ikea-led-obegraensad"
RELEASES_URL = f"https://api.github.com/repos/{FIRMWARE_REPOSITORY}/releases"
#: Releases read: enough to recognize the builds of the last months.
RELEASES_PAGE = 20
GITHUB_TIMEOUT = aiohttp.ClientTimeout(total=30)
DOWNLOAD_TIMEOUT = aiohttp.ClientTimeout(total=120)
#: An app image of the ESP chips starts with this byte.
IMAGE_MAGIC = 0xE9
#: Offset of the chip id (2 bytes, little endian) in an ESP32 app image.
CHIP_ID_OFFSET = 12


@dataclass(frozen=True)
class Board:
    """A board the firmware is built for."""

    #: Option value (lower case: a translation key) for the PlatformIO
    #: environment of the build.
    key: str
    asset: str
    chip: str
    #: Chip id in the image header (ESP32 family), None for ESP8266.
    chip_id: int | None

    @property
    def updatable(self) -> bool:
        """Whether an official build can be installed over the air.

        ESP8266 builds have the Wi-Fi credentials compiled in (empty in the
        official ones): the lamp would lose its network.
        """
        return self.chip_id is not None


BOARDS: dict[str, Board] = {
    board.key: board
    for board in (
        Board("esp32dev", "esp32dev_firmware.bin", "ESP32", 0x0000),
        Board("esp32-wemos", "ESP32-wemos_firmware.bin", "ESP32", 0x0000),
        Board("esp32c3", "esp32c3_firmware.bin", "ESP32-C3", 0x0005),
        Board("esp32s3", "esp32s3_firmware.bin", "ESP32-S3", 0x0009),
        Board("nodemcuv2", "nodemcuv2_firmware.bin", "ESP8266", None),
        Board("d1_mini", "d1_mini_firmware.bin", "ESP8266", None),
        Board("d1_mini_pro-ota", "d1_mini_pro_ota_firmware.bin", "ESP8266", None),
    )
}
BOARD_BY_ASSET = {board.asset: board for board in BOARDS.values()}


class FirmwareError(Exception):
    """A firmware cannot be found, downloaded or installed."""


@dataclass(frozen=True)
class FirmwareAsset:
    """The build of a release for one board."""

    board: str
    size: int
    url: str
    #: SHA-256 published by GitHub (hex), None when unknown.
    sha256: str | None


@dataclass(frozen=True)
class FirmwareRelease:
    """A published release of the firmware."""

    version: str
    url: str
    notes: str
    assets: dict[str, FirmwareAsset]


@dataclass(frozen=True)
class RunningFirmware:
    """What a lamp runs, as far as it can be told."""

    #: Chip of the board, or the chip family when the board is unknown.
    chip: str | None
    board: str | None
    #: Version of an official build, None for another build or when unknown.
    version: str | None
    #: How the board is known: "firmware" (official build), "options".
    board_source: str | None


def parse_releases(payload: Any) -> list[FirmwareRelease]:
    """The published releases (no drafts, no pre-releases), newest first."""
    releases = []
    for item in payload if isinstance(payload, list) else []:
        if item.get("draft") or item.get("prerelease") or not item.get("tag_name"):
            continue
        assets = {}
        for asset in item.get("assets", []):
            board = BOARD_BY_ASSET.get(asset.get("name"))
            if board is None:
                continue
            digest = str(asset.get("digest") or "")
            assets[board.key] = FirmwareAsset(
                board=board.key,
                size=int(asset.get("size") or 0),
                url=str(asset.get("browser_download_url")),
                sha256=digest.removeprefix("sha256:") if digest else None,
            )
        releases.append(
            FirmwareRelease(
                version=str(item["tag_name"]).removeprefix("v"),
                url=str(item.get("html_url") or ""),
                notes=str(item.get("body") or ""),
                assets=assets,
            )
        )
    return releases


async def async_fetch_releases(session: aiohttp.ClientSession) -> list[FirmwareRelease]:
    """The latest releases of the firmware, from GitHub."""
    try:
        async with session.get(
            RELEASES_URL,
            params={"per_page": RELEASES_PAGE},
            headers={"Accept": "application/vnd.github+json"},
            timeout=GITHUB_TIMEOUT,
        ) as response:
            response.raise_for_status()
            payload = await response.json()
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        msg = f"cannot read the firmware releases: {err}"
        raise FirmwareError(msg) from err
    return parse_releases(payload)


def identify(
    releases: list[FirmwareRelease], size: int | None
) -> tuple[str | None, str | None]:
    """The board and the version of an official build of ``size`` bytes.

    The board is None when no build or builds of several boards have that
    size (the ESP8266 boards share theirs); the version is None when it is
    not one build.
    """
    if not size:
        return None, None
    matches = {
        (asset.board, release.version)
        for release in releases
        for asset in release.assets.values()
        if asset.size == size
    }
    boards = {board for board, _ in matches}
    if len(boards) != 1:
        return None, None
    (board,) = boards
    versions = {version for _, version in matches}
    return board, versions.pop() if len(versions) == 1 else None


def running_firmware(
    metadata: dict[str, Any] | None,
    releases: list[FirmwareRelease],
    configured_board: str | None,
) -> RunningFirmware:
    """What the lamp runs, from its OTA metadata and the known releases."""
    family = str(metadata["hw"]) if metadata and metadata.get("hw") else None
    size = metadata.get("fwu") if metadata else None
    board, version = identify(releases, size if isinstance(size, int) else None)
    source = "firmware" if board else None
    if board is None and configured_board in BOARDS:
        board, source = configured_board, "options"
    chip = BOARDS[board].chip if board else family
    return RunningFirmware(chip=chip, board=board, version=version, board_source=source)


def check_image(firmware: bytes, board: Board) -> None:
    """Refuse a file that is not an app image for the chip of ``board``."""
    if len(firmware) <= CHIP_ID_OFFSET + 1 or firmware[0] != IMAGE_MAGIC:
        msg = "the file is not a firmware image"
        raise FirmwareError(msg)
    chip_id = int.from_bytes(firmware[CHIP_ID_OFFSET : CHIP_ID_OFFSET + 2], "little")
    if chip_id != board.chip_id:
        msg = f"the image is for chip id {chip_id:#06x}, not for {board.chip}"
        raise FirmwareError(msg)


async def async_download(session: aiohttp.ClientSession, asset: FirmwareAsset) -> bytes:
    """Download a build and check its size and SHA-256."""
    try:
        async with session.get(asset.url, timeout=DOWNLOAD_TIMEOUT) as response:
            response.raise_for_status()
            firmware = await response.read()
    except (aiohttp.ClientError, TimeoutError) as err:
        msg = f"cannot download {asset.url}: {err}"
        raise FirmwareError(msg) from err
    if len(firmware) != asset.size:
        msg = f"downloaded {len(firmware)} bytes instead of {asset.size}"
        raise FirmwareError(msg)
    if asset.sha256 and hashlib.sha256(firmware).hexdigest() != asset.sha256:
        msg = "the SHA-256 of the download does not match the release"
        raise FirmwareError(msg)
    _LOGGER.debug("Downloaded %s (%d bytes)", asset.url, len(firmware))
    return firmware
