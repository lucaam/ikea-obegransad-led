"""scripts/release/package.py: the zip HACS and the Marketplace install."""

import importlib.util
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release" / "package.py"
COMPONENT = ROOT / "custom_components" / "ikea_obegransad_led"


def load_module():
    spec = importlib.util.spec_from_file_location("_release_package", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pkg = load_module()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A copy of the repository files the package is built from."""
    copy = tmp_path / "repo"
    shutil.copytree(COMPONENT, copy / "custom_components" / "ikea_obegransad_led")
    shutil.copy(ROOT / "hacs.json", copy / "hacs.json")
    cache = copy / "custom_components" / "ikea_obegransad_led" / "__pycache__"
    cache.mkdir(exist_ok=True)
    (cache / "const.cpython-314.pyc").write_bytes(b"cache")
    return copy


def test_the_zip_has_the_integration_at_its_root(root: Path, tmp_path: Path) -> None:
    target = pkg.build("1.2.3", tmp_path / "dist", root)

    assert target.name == json.loads((ROOT / "hacs.json").read_text())["filename"]
    with zipfile.ZipFile(target) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        const = archive.read("const.py").decode()
    expected = {
        p.relative_to(COMPONENT).as_posix()
        for p in COMPONENT.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert names == expected
    assert {"manifest.json", "brand/icon.png", "translations/en.json"} <= names
    assert manifest["version"] == "1.2.3"
    assert 'VERSION: Final = "1.2.3"' in const
    assert "0.0.0" not in const


def test_the_zip_is_reproducible(root: Path, tmp_path: Path) -> None:
    first = pkg.build("1.2.3", tmp_path / "a", root).read_bytes()
    second = pkg.build("1.2.3", tmp_path / "b", root).read_bytes()

    assert first == second


@pytest.mark.parametrize("version", ["1.2", "v1.2.3", "1.2.3-rc.1", "01.2.3"])
def test_only_release_versions(root: Path, tmp_path: Path, version: str) -> None:
    with pytest.raises(pkg.PackageError, match="not a release version"):
        pkg.build(version, tmp_path, root)


def test_the_repository_must_hold_the_placeholder(root: Path, tmp_path: Path) -> None:
    manifest = root / "custom_components" / "ikea_obegransad_led" / "manifest.json"
    data = json.loads(manifest.read_text())
    data["version"] = "0.5.1"
    manifest.write_text(json.dumps(data))

    with pytest.raises(pkg.PackageError, match="manifest.json must hold"):
        pkg.build("1.2.3", tmp_path / "dist", root)


def test_const_must_hold_the_placeholder_once(root: Path, tmp_path: Path) -> None:
    const = root / "custom_components" / "ikea_obegransad_led" / "const.py"
    const.write_text(const.read_text().replace('VERSION: Final = "0.0.0"', ""))

    with pytest.raises(pkg.PackageError, match="const.py must hold"):
        pkg.build("1.2.3", tmp_path / "dist", root)


def test_required_files(root: Path, tmp_path: Path) -> None:
    (root / "custom_components" / "ikea_obegransad_led" / "brand" / "icon.png").unlink()

    with pytest.raises(pkg.PackageError, match="brand/icon.png"):
        pkg.build("1.2.3", tmp_path / "dist", root)


def test_hacs_json_must_ask_for_the_zip(root: Path, tmp_path: Path) -> None:
    (root / "hacs.json").write_text(json.dumps({"name": "x"}))

    with pytest.raises(pkg.PackageError, match="zip_release"):
        pkg.build("1.2.3", tmp_path / "dist", root)


def test_the_script_runs_standalone(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--version", "0.0.1", "--output", tmp_path],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "ikea-obegransad-led.zip sha256:" in result.stdout

    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--version", "x", "--output", tmp_path],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 1
    assert "error: 'x' is not a release version" in result.stderr
