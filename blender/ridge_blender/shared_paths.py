"""A .blend used on more than one computer (0.105.39, Fen 261223: a colleague's .blend on a Mac, its trees pink:
"I would think this would work because theyre supposed to be saved in the Ridge Files folder ... so that it will
work on both our computers?").

Blender keeps every picture and every linked file by the path it had when it was loaded, and what Ridge renders
into Ridge Files it loaded by its whole path: "H:\\Shared drives\\...\\Ridge Files\\..." on the computer that
made it, which is no file on another. The pictures are there, beside the project; only the .blend looks for them
somewhere else. Two halves:

* `found_again`, when a project is opened: every picture and every linked .blend this file reads whose file is not
  where the .blend says is looked for from the project's folder and the .blend's own (`util.find_moved`: its name
  there, or its last folders under the folders above, so through a shared drive under another root), pointed at
  what is found and read again. What is still missing is said in the log, by name.
* `kept_relative`, before the .blend is saved: those that lie under the project's folder are kept by their path
  from the .blend ("//..."), which is the same on every computer that has the folder.

Only paths in this .blend change: no file is moved, copied or written.
"""

from __future__ import annotations

import os

import bpy

from .ridge_core import log as ridge_log
from .ridge_core import util


def _file_of(block) -> str:
    """The file a picture or a linked .blend is read from, as this computer would open it ("" when it has none:
    packed, generated, or never saved)."""
    path = getattr(block, "filepath", "") or ""
    if not path:
        return ""
    if getattr(block, "packed_file", None) is not None:
        return ""
    if isinstance(block, bpy.types.Image) and block.source not in ("FILE", "SEQUENCE", "MOVIE"):
        return ""
    return bpy.path.abspath(path)


def _blocks():
    yield from bpy.data.images
    yield from bpy.data.libraries


def missing() -> list:
    """The names of the pictures and linked files this .blend reads that are not files on this computer."""
    out = []
    for b in _blocks():
        f = _file_of(b)
        if f and not os.path.isfile(f):
            out.append(util.file_name(b.filepath))
    return sorted(set(out))


def found_again(session) -> int:
    """Pictures and linked files that are not where this .blend says, found from the project's folder or the
    .blend's and read from there. Returns how many were found; says in the log how many, and what is still missing.
    Never in the way of opening: a file that can't be read again is said and left."""
    project = getattr(session, "project", None)
    bases = []
    if project is not None and getattr(project, "path", None):
        bases.append(os.path.dirname(str(project.path)))
    if bpy.data.filepath:
        bases.append(os.path.dirname(bpy.data.filepath))
    if not bases:
        return 0
    n, still = 0, []
    for b in list(_blocks()):
        f = _file_of(b)
        if not f or os.path.isfile(f):
            continue
        raw = b.filepath[2:] if b.filepath.startswith("//") else b.filepath
        got = next((g for g in (util.find_moved(raw, base) for base in bases) if g), "")
        if not got:
            still.append(util.file_name(b.filepath))
            continue
        try:
            b.filepath = got
            b.reload()
            n += 1
        except Exception as e:  # never silently
            ridge_log.caught(e, f"reading {util.file_name(got)} from where it was found")
    if n:
        ridge_log.note(f"{n} picture{'' if n == 1 else 's'} or linked file{'' if n == 1 else 's'} this Blender file "
                       "looked for on another computer found from the project's folder")  # fmt: skip
    if still:
        names = sorted(set(still))
        ridge_log.note(f"{len(names)} file{'' if len(names) == 1 else 's'} this Blender file reads not found on this "
                       f"computer: {', '.join(names[:8])}{' …' if len(names) > 8 else ''} (File › External Data › "
                       "Find Missing Files, or they are another person's own library)", "WARNING")  # fmt: skip
    return n


def kept_relative(session) -> int:
    """Before the .blend is saved: every picture and linked file under the project's folder kept by its path from
    this .blend. Returns how many were changed. A .blend not saved yet has no folder to count from: nothing done
    (the next save does it); a file on another drive than the .blend stays as it is."""
    project = getattr(session, "project", None)
    if project is None or not getattr(project, "path", None) or not bpy.data.filepath:
        return 0
    root = os.path.realpath(os.path.dirname(str(project.path)))
    n = 0
    for b in list(_blocks()):
        if not b.filepath or b.filepath.startswith("//"):
            continue
        f = _file_of(b)
        if not f or not os.path.isfile(f):
            continue
        real = os.path.realpath(f)
        if not (real == root or real.startswith(root + os.sep)):
            continue
        try:
            rel = bpy.path.relpath(f)
        except ValueError:  # (another drive than the .blend)
            continue
        if rel.startswith("//"):
            b.filepath = rel
            n += 1
    return n
