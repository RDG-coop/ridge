"""Ridge extensions: RDG's own Blender add-ons (Sun Shade), kept in the Ridge repository and
shipped inside Ridge for Blender (nothing more to download, except an outside program an extension
says it needs, such as VI-Suite). Each is switched on or off in Ridge's preferences; switched-off
extensions are never imported, so they cost nothing.

An extension is a package here with an EXTENSION (Extension) in its __init__ and a ``blender``
module that registers panels under Ridge's Tools panel. The build copies this folder into
ridge_blender/extensions. (RDG's QGIS scripts and models left the repository in 0.11, Fen 261123:
they live in QGIS's own Scripts and Models folders.)
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Extension:
    id: str
    name: str
    description: str
    apps: tuple = ("blender",)
    needs: str = ""  # an outside program it needs, in plain words ("" when nothing)
    default_on: bool = True
    tools: tuple = field(default_factory=tuple)  # Processing algorithm ids it adds (QGIS)

    def module(self, app: str):
        """The extension's module for an app (imported only when switched on)."""
        return importlib.import_module(f"{__name__}.{self.id}.{app}")


IDS = ("sunshade",)  # QGIS scripts and models left the repository (Fen 261123)


def all_extensions() -> list[Extension]:
    out = []
    for i in IDS:
        try:
            out.append(importlib.import_module(f"{__name__}.{i}").EXTENSION)
        except ImportError as e:  # a broken extension never stops Ridge; it says why instead
            out.append(Extension(i, i, f"Couldn't be loaded: {e}", apps=()))
    return out


def for_app(app: str) -> list[Extension]:
    return [e for e in all_extensions() if app in e.apps]
