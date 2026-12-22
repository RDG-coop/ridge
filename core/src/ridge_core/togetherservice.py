"""Working Together's part of the session: who else has the IFC open, the file changed on disk, conflicts and their
settling, the team's history (0.21, Fen 261202).

The session's part that was `HostSession.TeamMixin` (moved in 0.105, the outside review of 0.102.0's R5: the
session composed of services); `session.together` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class TogetherService:
    """Working together (0.21, Fen 261202; ridge_core.team): who else has the IFC open, their
    saves, read-only, Get their changes, Drive's copies, and the conflicts list. Each app calls
    team_tick every team.BEAT_S seconds and redraws its status line when it says so."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    _team_notice = None
    _disk_seen = None  # (mtime, size, fingerprint) of the IFC on disk, last looked at

    def team(self):
        return getattr(self.project, "team", None) if self.project is not None else None

    def team_tick(self) -> bool:
        """Say we're still here (and where), look at the others. Returns True when what the status
        line says about them changed."""
        t = self.team()
        if t is None:
            changed = self._team_notice is not None
            self._team_notice = None
            return changed
        try:
            t.beat(where=f"{self.session.phase_name()} › {self.session.state_name()}")
            notice = self._work_out_team_notice(t)
        except Exception as e:  # never silently, never stopping the app
            log.caught(e, "looking at who else has the project open")
            notice = None
        changed = notice != self._team_notice
        self._team_notice = notice
        return changed

    _disk_stat = None  # (path, mtime, size, project, snapshot) last looked at by disk_changed (0.61.0)
    _disk_changed = False
    disk_dismissed = None  # the (mtime, size) whose notice was put away ("Keep working")

    def disk_changed(self) -> bool:
        """Whether the IFC on disk was saved by something else since this session opened or last saved it (0.61.0,
        Fen 261214: "In QGIS, when Ive saved in another file, it automatically throws a nice warning at the top ...
        giving me the option to reload. It would be nice if there was something comparable in Blender"): its
        contents compared (merge.changed_on_disk) only when its time or size moved, so it is cheap to ask often."""
        from pathlib import Path

        from . import merge

        p = self.project
        if p is None or not getattr(p, "path", None) or getattr(self.session, "saving", False):
            return False
        try:
            st = Path(p.path).stat()
        except OSError:
            return False
        # (the project and its snapshot in the key: a Reload or a Save takes a new one, compared afresh)
        key = (str(p.path), st.st_mtime, st.st_size, id(p), str(getattr(p, "snapshot", "")))
        if key != self._disk_stat:
            self._disk_stat = key
            try:
                self._disk_changed = merge.changed_on_disk(p, p.path)
            except Exception as e:  # never in the way
                log.caught(e, "looking whether the file changed on disk")
                self._disk_changed = False
        return self._disk_changed and self.disk_dismissed != key[1:3]

    def dismiss_disk_change(self) -> None:
        """The notice put away until the file changes on disk again."""
        if self._disk_stat is not None:
            self.disk_dismissed = self._disk_stat[1:3]

    def _disk_fingerprint(self):
        from pathlib import Path

        from . import merge

        path = Path(self.project.path)
        try:
            st = path.stat()
        except OSError:
            return None
        key = (st.st_mtime, st.st_size)
        if self._disk_seen is None or self._disk_seen[:2] != key:
            self._disk_seen = (*key, merge.file_hash(path))
        return self._disk_seen[2]

    def _work_out_team_notice(self, t) -> dict | None:
        from . import merge, team

        p = self.project
        others = t.here()
        details = [f"Also open: {team.describe(o)}" for o in others]
        n_conf = len(merge.conflicts(p))
        if n_conf:
            details.append(f"{n_conf} conflict{'s' if n_conf > 1 else ''} to look at: Working Together › Conflicts")
        if getattr(p, "read_only", False):
            who = next((o for o in others if o.get("name") != t.name), others[0] if others else {})
            text = f"Read-only: {team.describe(who)}" if who else "Read-only"
            return {"kind": "warning", "text": text, "details": details,
                    "actions": [("edit_anyway", "Edit anyway", "Edit it too: your changes and theirs are merged "
                                 "when each of you saves")]}  # fmt: skip
        saves = t.saves_since(getattr(p, "base_time", ""), getattr(p, "base_fp", None))
        disk = self._disk_fingerprint()
        if saves:
            last = saves[-1]
            what = f": {last['summary']}" if last.get("summary") else ""
            lead = f"{last['name']} saved at {team.clock(last['time'])}{what}"
            if disk == last.get("fingerprint"):
                return {"kind": "warning", "text": lead, "details": details,
                        "actions": [("get_changes", "Get their changes", "Merge their save into what you have open "
                                     "(yours kept; not saved until you Save)")]}  # fmt: skip
            return {"kind": "warning", "text": f"{lead} (their file is still arriving)", "details": details,
                    "actions": []}  # fmt: skip
        if disk is not None and disk != getattr(p, "base_fp", disk):
            return {"kind": "warning", "text": "The file was saved elsewhere since you opened it", "details": details,
                    "actions": [("get_changes", "Get the changes", "Merge that save into what you have open "
                                 "(yours kept; not saved until you Save)")]}  # fmt: skip
        copies = team.drive_copies(p.path)
        if copies:
            return {"kind": "warning", "text": f"Google Drive kept a second copy: {copies[0].name}",
                    "details": details,
                    "actions": [("merge_copy", "Merge it in", "Merge that copy's changes into what you have open; "
                                 "the copy is then moved into the Conflicts folder")]}  # fmt: skip
        if details:
            return {"kind": "ok", "text": "", "details": details, "actions": []}
        return None

    def team_notice(self) -> dict | None:
        return self._team_notice

    def edit_anyway(self) -> str:
        from . import merge

        merge.edit_anyway(self.project)
        self.team_tick()
        return "You can edit and save it now: your changes and theirs are merged when each of you saves"

    def get_their_changes(self, source=None) -> str:
        """Their save (or a Drive copy) merged into what's open. The app redraws after."""
        from pathlib import Path

        from . import merge, team

        r = merge.get_their_changes(self.project, source)
        if source:  # (a Drive copy, merged: moved out of the way, kept)
            src = Path(source)
            dest = team.folder(self.project.path, team.CONFLICTS) / f"Merged copy {src.name}"
            try:
                src.replace(dest)
            except OSError as e:
                log.caught(e, "moving the merged copy into Conflicts")
        self.session.ifc_dirty = True
        self.forget_after_model_change()
        self.team_tick()
        n = len(r["conflicts"])
        tail = f"; {n} conflict{'s' if n > 1 else ''}: theirs kept, yours set aside (Conflicts)" if n else ""
        return f"Got the changes from {r['from']}{tail}. Not saved until you Save."

    def merge_copy(self) -> str:
        from . import team

        copies = team.drive_copies(self.project.path)
        if not copies:
            return "No copy to merge"
        return self.get_their_changes(copies[0])

    def forget_after_model_change(self) -> None:
        """The model was replaced (merged): what was remembered of the old one let go."""
        self.session.drop_caches()
        self.session._grade = None

    # the conflicts list
    def conflict_items(self) -> list:
        from . import merge
        from .panel import Item

        return [Item(id=c["id"], name=c["text"], kind="conflict", info=c.get("other", "")) for c in
                merge.conflicts(self.project)]  # fmt: skip

    def conflict_options(self, cid):
        from . import merge, team
        from .panel import Field, OptionsView

        c = next((c for c in merge.conflicts(self.project) if c["id"] == cid), None)
        if c is None:
            return None
        fields = [
            (Field("conflict_note", "", "note", ""), f"{c['text']}. {c['other']}'s was kept (saved "
             f"{team.clock(c.get('when'))}); yours was set aside."),
            (Field("conflict_mine", "Use mine", "button", "Put your version of this back (saved at the next "
                   "Save)"), None),
            (Field("conflict_theirs", "Keep theirs", "button", "Keep it as it is, and take it off this list"), None),
        ]  # fmt: skip
        return OptionsView(fields=fields)

    def settle_conflict(self, cid, use_mine: bool) -> str:
        from . import merge

        said = merge.settle(self.project, cid, use_mine)
        if use_mine:
            self.session.ifc_dirty = True
            self.forget_after_model_change()
        self.team_tick()
        return said

    def team_history(self, limit: int = 30) -> list[str]:
        """The last things people did, in words (Working Together)."""
        from . import team

        t = self.team()
        if t is None:
            return []
        out = []
        for e in t.history(limit):
            what = e.get("summary", "")
            out.append(f"{team.clock(e.get('time'))}  {e.get('name')} ({e.get('app')}) {e.get('event')}"
                       + (f": {what}" if what else ""))  # fmt: skip
        return out
