#!/usr/bin/env python3
"""Build the release zip that HACS and the Home Assistant Marketplace install.

    package.py --version 1.2.3 --output DIR

The zip holds the content of ``custom_components/ikea_obegransad_led`` at its
root (HACS extracts it into that folder: ``zip_release`` and ``filename`` in
hacs.json), with the release version written into manifest.json and const.py
(the repository keeps the placeholder 0.0.0). Python caches are left out,
and every entry gets the same timestamp: the same commit and version always
give the same bytes.

Only the standard library: the release workflow runs it before installing
anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOMAIN = "ikea_obegransad_led"
PLACEHOLDER = "0.0.0"
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
CONST_VERSION = re.compile(r'^VERSION: Final = "(?P<version>[^"]*)"$', re.MULTILINE)
#: Never in the zip.
EXCLUDED_DIRS = frozenset({"__pycache__"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo"})
#: Every entry of the zip gets this timestamp (the earliest zip allows).
TIMESTAMP = (1980, 1, 1, 0, 0, 0)
#: The dashboard card, built from card/ by ``npm run card:build`` (not
#: committed: the release builds it before packaging).
CARD = "frontend/ikea-obegransad-card.js"
#: Files the integration cannot do without.
REQUIRED = (
    "__init__.py",
    "manifest.json",
    "translations/en.json",
    "brand/icon.png",
    CARD,
)


class PackageError(Exception):
    """The zip cannot be built (reported without a traceback)."""


def asset_name(root: Path = ROOT) -> str:
    """The file name of the release asset (``filename`` in hacs.json)."""
    hacs = json.loads((root / "hacs.json").read_text(encoding="utf-8"))
    if not hacs.get("zip_release") or not hacs.get("filename"):
        msg = "hacs.json must set zip_release and filename"
        raise PackageError(msg)
    return str(hacs["filename"])


def _files(source: Path) -> list[Path]:
    files = []
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if path.is_file() and path.suffix not in EXCLUDED_SUFFIXES:
            files.append(path)
    return files


def _manifest(text: str, version: str) -> str:
    manifest = json.loads(text)
    if manifest.get("version") != PLACEHOLDER:
        msg = f"manifest.json must hold the version {PLACEHOLDER} (it is set here)"
        raise PackageError(msg)
    manifest["version"] = version
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"


def _const(text: str, version: str) -> str:
    found = CONST_VERSION.findall(text)
    if found != [PLACEHOLDER]:
        msg = f'const.py must hold exactly one VERSION: Final = "{PLACEHOLDER}"'
        raise PackageError(msg)
    return CONST_VERSION.sub(f'VERSION: Final = "{version}"', text)


def build(version: str, output: Path, root: Path = ROOT) -> Path:
    """Write the zip of ``version`` into ``output``; its path."""
    if not VERSION.match(version):
        msg = f"{version!r} is not a release version like 1.2.3"
        raise PackageError(msg)
    source = root / "custom_components" / DOMAIN
    files = _files(source)
    names = {path.relative_to(source).as_posix() for path in files}
    missing = [name for name in REQUIRED if name not in names]
    if missing:
        msg = f"{source} has no {', '.join(missing)}"
        if CARD in missing:
            msg += " (build the card first: npm ci && npm run card:build)"
        raise PackageError(msg)
    output.mkdir(parents=True, exist_ok=True)
    target = output / asset_name(root)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            name = path.relative_to(source).as_posix()
            data = path.read_bytes()
            if name == "manifest.json":
                data = _manifest(data.decode("utf-8"), version).encode("utf-8")
            elif name == "const.py":
                data = _const(data.decode("utf-8"), version).encode("utf-8")
            info = zipfile.ZipInfo(name, date_time=TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return target


def main(argv: list[str] | None = None) -> int:
    """Build the zip and print its path and SHA-256."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", required=True, help="release version, 1.2.3")
    parser.add_argument("--output", type=Path, required=True, help="directory")
    args = parser.parse_args(argv)
    try:
        target = build(args.version, args.output)
    except PackageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"{target} sha256:{digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
