"""The office plant library: its folder on the shared drive, read once and kept, the species saved to it and its newer
values taken, its tables in and out (plantlibrary.py).

The session's part that was `HostSession.LibraryMixin` (moved in 0.105.6, the outside review of 0.102.0's R5: the
session composed of services); `session.library` in both apps.
"""

from __future__ import annotations


class LibraryService:
    """The office plant library's part of the session: read once and kept, it outlives a project."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- the office plant library (0.23, Fen 261203; ridge_core.plantlibrary): a folder on the shared
    # drive, chosen once on this computer (both apps), never in the IFC

    _library = None
    _library_error = ""

    def library_folder(self) -> str:
        from . import plantlibrary

        return plantlibrary.folder_setting()

    def set_library_folder(self, folder) -> str:
        """The office library's folder (its four tables made there, empty, when it is new)."""
        from . import plantlibrary

        plantlibrary.set_folder_setting(folder)
        self._library = None
        lib = self.plant_library()
        return f"The office plant library: {lib.folder} ({len(lib.species)} species)"

    def plant_library(self, quiet: bool = False):
        """The office plant library (read once; again after it changes), or None when no folder is set.
        quiet: a library that can't be read gives None (its reason kept for the panel) instead of an error."""
        from pathlib import Path

        from . import plantlibrary

        folder = self.library_folder()
        if not folder:
            if quiet:
                return None
            raise plantlibrary.LibraryError(
                "Choose the office plant library's folder first (Office library › Folder)"
            )
        if self._library is not None and Path(self._library.folder) == Path(folder):
            return self._library
        try:
            self._library = plantlibrary.PlantLibrary.open(folder)
            self._library_error = ""
        except (plantlibrary.LibraryError, OSError) as e:
            self._library_error = str(e)
            if quiet:
                return None
            raise
        return self._library

    def library_view(self):
        """Planting › Office library: its folder, what this project's species need, and its buttons."""
        from . import panel, plantlibrary, plants

        view = panel.OptionsView()
        folder = self.library_folder()
        folder_f, from_f, file_f = panel.FIELDS["OfficeLibrary"]
        view.fields = [(folder_f, folder)]
        # (0.105.30: where the plan symbols are read from, and what was found there)
        from . import plansymbols

        chosen = self.symbols_file()
        custom = bool(chosen) or self._symbols_custom
        view.fields.append((from_f, "file" if custom else "office"))
        if custom:
            view.fields.append((file_f, chosen))
        symbols = plansymbols.said(self.symbols_source(), custom)
        lib = self.plant_library(quiet=True)
        if lib is None:
            view.lines = [self._library_error or "No office library chosen yet: pick its folder (…)", symbols]
            return view
        view.lines = [f"{len(lib.species)} species, {len(lib.sizes)} planted sizes, {len(lib.rates)} growth rates",
                      symbols]  # fmt: skip
        if self.project is not None:
            types = list(plants.species_types(self.project).values())
            missing = [t for t in types if plantlibrary.needs(self.project, t)]
            unknown = [t for t in types if lib.find(plantlibrary.species_name(t)) is None]
            if missing:
                names = ", ".join(sorted(plantlibrary.species_name(t) for t in missing)[:4])
                more = f" and {len(missing) - 4} more" if len(missing) > 4 else ""
                view.lines.append(f"Needs information: {len(missing)} species ({names}{more}); "
                                  "Show › Needs information lists them")  # fmt: skip
            if unknown:
                view.lines.append(f"Not in the office library yet: {len(unknown)} species")
            newer = plantlibrary.newer(self.project, lib)
            if newer:
                view.lines.append(f"The office library has newer values for {len(newer)} species")
                view.buttons.append(("library_take_newer", "Take the library's newer values"))
        view.buttons += [
            ("library_schedule", "Import Plant Schedule…"),
            ("library_landfx_tables", "Import LandFX tables…"),
            ("library_save", "Save this project's species to the library"),
            ("library_export", "Export a table (.csv)…"),
            ("library_import", "Import a table (.csv)…"),
            ("library_open", "Open its folder"),
        ]
        return view

    def set_library_option(self, key, value) -> str:
        if key == "LibraryFolder":
            return self.set_library_folder(value) if str(value or "").strip() else ""
        if key == "SymbolsFrom":  # (0.105.30)
            self._symbols_custom = str(value) == "file"
            return self.set_symbols_file("") if not self._symbols_custom and self.symbols_file() else ""
        if key == "SymbolsFile":
            return self.set_symbols_file(value)
        raise KeyError(key)

    _symbols_custom = False  # "A file I choose" picked, its file not chosen yet (the field shown to choose it)

    def symbols_file(self) -> str:
        from . import plantlibrary

        return plantlibrary.symbols_setting()

    def symbols_source(self) -> str:
        """Where the office's plan symbols are read from: the file chosen on this computer, else the office
        library's folder (0.105.30)."""
        return self.symbols_file() or self.library_folder()

    def set_symbols_file(self, path) -> str:
        """The style database the plan symbols are read from ("" : the office library's folder again)."""
        from . import plansymbols, plantlibrary

        path = str(path or "").strip()
        plantlibrary.set_symbols_setting(path)
        plansymbols.forget()
        if path:
            self._symbols_custom = True
        return plansymbols.said(self.symbols_source(), bool(path))

    def library_fill(self) -> str:
        """The library's values onto this project's species that have none (said in words)."""
        lib = self.plant_library(quiet=True)
        if lib is None or self.project is None:
            return ""
        from . import plantlibrary

        got = plantlibrary.apply(self.project, lib)
        if got["values"]:
            self.session.ifc_dirty = True
            self.session.timeline.forget_life()
            return f"The office library gave {got['values']} values to {got['species']} species"
        return ""

    def import_plant_schedule(self, path) -> str:
        """Fen 261203: the whole LandFX Plant Schedule export; its new species appended to the office
        library, blanks filled, differences listed; then this project's species take its values."""
        lib = self.plant_library()
        rep = lib.merge_schedule(path)
        said = f"Plant Schedule into the office library: {rep.text()}"
        if rep.differ:
            first = "; ".join(f"{b} {c}: library {o}, schedule {n}" for b, c, o, n in rep.differ[:3])
            said += f" ({first}{' …' if len(rep.differ) > 3 else ''})"
        filled = self.library_fill()
        return said + (f". {filled}" if filled else "")

    def import_library_landfx_tables(self, as_planted=None, growth_rates=None, height_width=None) -> str:
        """The office's LandFX tables into the library: their three files, or (as_planted a folder) the
        folder holding LandFX's exports, found by their names."""
        from pathlib import Path

        if as_planted is not None and Path(as_planted).is_dir() and growth_rates is None and height_width is None:
            folder = Path(as_planted)

            def one(*words):
                for w in words:
                    hits = sorted(folder.glob(f"*{w}*.xls*")) + sorted(folder.glob(f"*{w}*.csv"))
                    if hits:
                        return hits[0]
                return None

            as_planted, growth_rates = one("As Planted", "Planted"), one("Growth")
            height_width = one("Height", "Width")
            if not (as_planted or growth_rates or height_width):
                raise ValueError(f"No As Planted, Growth Rates or Height/Width spreadsheet in {folder.name}")
        lib = self.plant_library()
        counts = lib.import_landfx_tables(as_planted, growth_rates, height_width)
        from . import plantlibrary

        said = ", ".join(f"{n} {plantlibrary.TABLE_LABELS[k]}" for k, n in counts.items()) or "Nothing"
        return f"Into the office library: {said}"

    def save_species_to_library(self) -> str:
        from . import plantlibrary, plants

        lib = self.plant_library()
        rep = plantlibrary.save_species(self.project, lib, list(plants.species_types(self.project).values()))
        return f"This project's species into the office library: {rep.text()}"

    def take_newer_library_values(self) -> str:
        from . import plantlibrary

        lib = self.plant_library()
        types = [t for t, _k in plantlibrary.newer(self.project, lib)]
        got = plantlibrary.apply(self.project, lib, types, update=True)
        self.session.ifc_dirty = self.session.ifc_dirty or bool(got["values"])
        self.session.timeline.forget_life()
        return f"The office library's newer values taken: {got['values']} values for {got['species']} species"

    def export_library_table(self, which, path) -> str:
        from . import plantlibrary

        out = self.plant_library().export(which, path)
        return f"{plantlibrary.TABLE_LABELS[which]} written to {out.name}"

    def import_library_table(self, which, path) -> str:
        from . import plantlibrary

        r = self.plant_library().import_csv(which, path)
        label = plantlibrary.TABLE_LABELS[which]
        said = f"{label} from {__import__('pathlib').Path(path).name}: " + (
            r.text() if hasattr(r, "text") else f"{r} rows"
        )
        filled = self.library_fill()
        return said + (f". {filled}" if filled else "")

    def unlock_plant(self, guid):
        from .landfx import PlantData

        PlantData(self.project).unlock(self.project.model.by_guid(guid))
        self.session.ifc_dirty = True

    def import_plant_template(self, path) -> str:
        """A LandFX Processed Template (.csv/.xls), or the four LandFX exports in one folder."""
        from pathlib import Path

        from .landfx import PlantData, ScheduleProcessor, read_template

        path = Path(path)
        if path.is_dir():

            def one(word):
                hits = sorted(path.glob(f"*{word}*.xls*")) + sorted(path.glob(f"*{word}*.csv"))
                if not hits:
                    raise ValueError(f"No “{word}” spreadsheet in {path.name}")
                return hits[0]

            rows = ScheduleProcessor(
                one("Plant Schedule"), one("As Planted"), one("Growth Rates"), one("Height")
            ).rows()
        else:
            rows = read_template(path)
        r = PlantData(self.project).apply(rows)
        self.session.ifc_dirty = True
        msg = f"LandFX values on {r['matched']} plants"
        if r["kept"]:
            msg += f"; {r['kept']} values edited here were kept"
        if r["unmatched"]:
            msg += f"; no schedule row for: {', '.join(r['unmatched'][:6])}" + (
                "…" if len(r["unmatched"]) > 6 else ""
            )
        return msg
