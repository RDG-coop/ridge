"""Updating a plugin from what was downloaded (0.56.4, Fen 261213: "when I hit the button to update ridge from zip,
it doesnt seem zip files ... That happens in both apps, QGIS and Blender").

A download can arrive as the zip, or already opened into a folder (a Mac's browser opens zips it thinks safe, and
some apps save an archive's contents). Either is taken: a zip as it is; a folder (or a file inside it) is put back
into a zip laid out as the plugin's own zip is, in the system's temporary folder."""

from __future__ import annotations

import glob
import os
import tempfile
import zipfile


def newest(prefix: str, folder: str = "~/Downloads") -> str:
    """The newest zip in folder whose name starts with prefix ("ridge_blender", "ridge_qgis"); "" when none."""
    found = glob.glob(os.path.join(os.path.expanduser(folder), f"{prefix}*.zip"))
    return max(found, key=os.path.getmtime) if found else ""


def _holder(path: str, marker: str) -> str:
    """The folder holding marker: path itself, one above it (a file picked inside it), or one level under it."""
    here = path if os.path.isdir(path) else os.path.dirname(path)
    for cand in (here, os.path.dirname(here)):
        if os.path.isfile(os.path.join(cand, marker)):
            return cand
    if os.path.isdir(here):
        for name in sorted(os.listdir(here)):
            sub = os.path.join(here, name)
            if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, marker)):
                return sub
    return ""


def as_zip(path: str, marker: str, top: str = "") -> str:
    """A zip to install from what was chosen. marker: the file that says a folder is the plugin ("metadata.txt" for
    QGIS, "blender_manifest.toml" for Blender). top: the folder name the zip's files go under ("ridge_qgis"; ""
    for Blender's extension, whose files are at the zip's root). Raises ValueError, in words, for anything else."""
    path = os.path.expanduser(str(path or ""))
    if path.lower().endswith(".zip") and os.path.isfile(path):
        return path
    folder = _holder(path, marker) if path else ""
    if not folder:
        raise ValueError(f"Choose the plugin's zip, or the folder it was opened into ({marker} inside it); "
                         f"{os.path.basename(path.rstrip(os.sep)) or 'nothing'} is neither")  # fmt: skip
    out = os.path.join(tempfile.mkdtemp(prefix="ridge-update-"), (top or os.path.basename(folder)) + ".zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                full = os.path.join(root, name)
                rel = os.path.relpath(full, folder)
                z.write(full, os.path.join(top, rel) if top else rel)
    return out
