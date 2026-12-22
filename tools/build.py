"""Build the QGIS plugin and the Blender extension from this repository.

    python tools/build.py            # both, into dist/
    python tools/build.py qgis       # one

Ridge Core is copied into each plugin (QGIS gets all of it; Blender skips
`intake`, which needs libraries Blender doesn't have). Blender's bundled
wheels are listed in blender/wheels.txt and downloaded once into blender/wheels.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core" / "src" / "ridge_core"
DIST = ROOT / "dist"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")
BLENDER_PLATFORMS = ["macosx_11_0_arm64", "macosx_10_12_x86_64", "win_amd64", "manylinux_2_17_x86_64"]


def _vendor_core(target: Path, exclude=()):
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(CORE, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", *exclude))
    shutil.copy2(ROOT / "LICENSE", target / "LICENSE")  # (Ridge Core's licence travels with its copy: GPL-3.0)
    shutil.copy2(ROOT / "docs" / "CHANGELOG.md", target / "CHANGELOG.md")  # (0.104.2: Help › What's new reads it)


PLUGIN_LICENCE = ("LICENSE", "NOTICE")  # the GPL-3.0 and the attribution notice, at each plugin's root


def _licences(target: Path):
    """The plugin's licence (GPL-3.0-or-later) and the NOTICE (attribution, what is under which licence) into it."""
    for name in PLUGIN_LICENCE:
        shutil.copy2(ROOT / name, target / name)


EXTENSIONS = ROOT / "extensions"
IFCMERGE_BRANCH = "ifcmerge-bin"  # CI's ifcmerge builds (.github/workflows/ifcmerge.yml, ifcmerge-vendor)


def _vendor_ifcmerge(core_target: Path) -> list[str]:
    """ifcmerge for each platform into ridge_core/vendor (ridge_core.merge.find_ifcmerge looks
    there), from the ifcmerge-bin branch CI writes. Without it the plugins still work: a save
    that needs merging offers Keep mine / Take theirs instead."""
    vendor = core_target / "vendor"
    vendor.mkdir(exist_ok=True)
    try:
        subprocess.run(["git", "fetch", "-q", "origin", IFCMERGE_BRANCH], cwd=ROOT, check=True)
        names = subprocess.run(
            ["git", "ls-tree", "--name-only", "FETCH_HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.split()
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"warning: no ifcmerge builds ({e}); the plugins will offer Keep mine / Take theirs", file=sys.stderr)
        return []
    for name in names:
        data = subprocess.run(["git", "show", f"FETCH_HEAD:{name}"], cwd=ROOT, check=True, capture_output=True).stdout
        (vendor / name).write_bytes(data)
        (vendor / name).chmod(0o755 if name.startswith("ifcmerge-") else 0o644)
    return names


def _vendor_extensions(target: Path):
    """RDG's extensions go into each plugin (switched on in Ridge's settings)."""
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(EXTENSIONS, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))


def _zip(src_dir: Path, zpath: Path, arc_root: Path):
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src_dir.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
                z.write(f, f.relative_to(arc_root))  # keeps the executable bit (ifcmerge)


def build_qgis() -> Path:
    plugin = ROOT / "qgis" / "ridge_qgis"
    _vendor_core(plugin / "ridge_core")
    _vendor_ifcmerge(plugin / "ridge_core")
    _licences(plugin)
    if (plugin / "extensions").exists():  # (QGIS has no extensions since 0.11: Fen 261123)
        shutil.rmtree(plugin / "extensions")
    version = re.search(r"^version=(.+)$", (plugin / "metadata.txt").read_text(), re.M).group(1).strip()
    DIST.mkdir(exist_ok=True)
    out = DIST / f"ridge_qgis-{version}.zip"
    _zip(plugin, out, plugin.parent)  # folder ridge_qgis/ at the zip root
    return out


def fetch_wheels() -> list[str]:
    """Download Blender's bundled wheels (all platforms) if not already present."""
    wdir = ROOT / "blender" / "wheels"
    wdir.mkdir(exist_ok=True)
    lines = [
        l.strip()
        for l in (ROOT / "blender" / "wheels.txt").read_text().splitlines()
        if l.strip() and not l.startswith("#")
    ]
    for line in lines:
        # "name==version" (pure: once; compiled: every platform) or
        # "name==version ; plat plat" (compiled, only these platforms: a package whose
        # versions differ by platform, or that has no build for some platform)
        req, _, plats = line.partition(";")
        req, plats = req.strip(), plats.split()
        if plats == ["sdist"]:  # (0.95.0: pure Python published only as source: its wheel made here, once)
            name = req.split("==")[0].replace("-", "_")
            if not any(wdir.glob(f"{name}-*.whl")):
                subprocess.run([sys.executable, "-m", "pip", "wheel", req, "--no-deps", "-w", str(wdir), "-q"],
                               check=True)  # fmt: skip
            continue
        pure = req.startswith(("laspy", "tifffile")) or plats == ["any"]  # ("any": a pure wheel, 0.95.0)
        for plat in [None] if pure else (plats or BLENDER_PLATFORMS):
            cmd = [
                sys.executable,
                "-m",
                "pip",
                "download",
                req,
                "--no-deps",
                "-d",
                str(wdir),
                "--only-binary=:all:",
                "--python-version",
                "3.13",
                "-q",
            ]
            if plat:
                cmd += ["--platform", plat]
            subprocess.run(cmd, check=True)
    return sorted(p.name for p in wdir.glob("*.whl"))


def build_blender() -> Path:
    addon = ROOT / "blender" / "ridge_blender"
    _vendor_core(addon / "ridge_core", exclude=("intake",))
    _vendor_ifcmerge(addon / "ridge_core")
    _vendor_extensions(addon / "extensions")
    _licences(addon)
    wheels = fetch_wheels()
    if (addon / "wheels").exists():
        shutil.rmtree(addon / "wheels")
    shutil.copytree(ROOT / "blender" / "wheels", addon / "wheels")
    manifest = addon / "blender_manifest.toml"
    text = manifest.read_text()
    block = "wheels = [\n" + "".join(f'  "./wheels/{w}",\n' for w in wheels) + "]"
    text = re.sub(r"wheels = \[[^\]]*\]", block, text, flags=re.S)
    manifest.write_text(text)
    version = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M).group(1)
    DIST.mkdir(exist_ok=True)
    out = DIST / f"ridge_blender-{version}.zip"
    _zip(addon, out, addon)  # manifest at the zip root
    return out


def versions() -> dict:
    """The version each part declares: the two plugins and Ridge Core (stamped into every IFC)."""
    qgis = re.search(r"^version=(.+)$", (ROOT / "qgis" / "ridge_qgis" / "metadata.txt").read_text(), re.M)
    blender = re.search(
        r'^version\s*=\s*"([^"]+)"', (ROOT / "blender" / "ridge_blender" / "blender_manifest.toml").read_text(), re.M
    )
    core = re.search(r'^__version__ = "([^"]+)"', (CORE / "__init__.py").read_text(), re.M)
    return {"qgis": qgis.group(1).strip(), "blender": blender.group(1), "core": core.group(1)}


def check_versions() -> str:
    """One version for all three, or the build stops: a file is stamped with Ridge Core's
    version, so a plugin zip carrying a different number would mislabel what wrote it."""
    v = versions()
    if len(set(v.values())) != 1:
        raise SystemExit(
            "Versions differ: "
            + ", ".join(f"{k} {n}" for k, n in v.items())
            + ". Bump qgis/ridge_qgis/metadata.txt, blender/ridge_blender/blender_manifest.toml, "
            "and core/src/ridge_core/__init__.py together."
        )
    return v["core"]


if __name__ == "__main__":
    check_versions()
    which = sys.argv[1:] or ["qgis", "blender"]
    for w in which:
        print({"qgis": build_qgis, "blender": build_blender}[w]())
