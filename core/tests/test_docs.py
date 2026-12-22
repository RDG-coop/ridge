"""The documents agree with the code (16 Dec 2026, Fen: "at each build, the docs are updated to make sure theyre
current"): tools/check_docs.py, run with the core suite so a build can't go out with them behind."""

import importlib.util
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "check_docs.py"


@pytest.mark.skipif(not TOOL.exists(), reason="run from the repository (tools/check_docs.py)")
def test_the_documents_agree_with_the_code():
    spec = importlib.util.spec_from_file_location("check_docs", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.problems() == []


PRIVATE = Path(__file__).resolve().parents[2] / "tools" / "check_private.py"


@pytest.mark.skipif(not PRIVATE.exists(), reason="run from the repository (tools/check_private.py)")
def test_nothing_private_gets_into_the_repository():
    """0.105.18 (Fen 261222: "Now that this plugin is public, should there be any rules about private information
    ... to make sure no test files with client names or locations make it into the repository?"): the rule was
    written (AGENTS.md, rule 4); this is what holds it. A site's data file, a screenshot, a path from someone's
    computer, an email address and a private name (from a list kept off the repository) are each said; made-up
    ones, Ridge's own fixtures, icons and addresses are not; and the repository itself is clean."""
    spec = importlib.util.spec_from_file_location("check_private", PRIVATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    texts = {
        "core/tests/test_x.py": 'p = open("/Users/realperson/Sites/Job/site.ifc")\nq = "/Users/someone/Site/a.shp"\n',
        "docs/notes.md": "write to jane.doe@somefirm.com or ridge@rdg.coop; see /home/claude/x\n",
        "docs/briefs/2026-01-01-x-y.md": "On Maple Hollow Farm the wall failed. Site A is fine.\n",
        "README.md": "GoogleDrive-pat@somefirm.com/Shared drives\n",
        "core/tests/test_y.py": 'f = "Plant Schedule_AbCd_260821.xls"\n',
    }
    files = [*texts, "core/tests/data/made_up.ifc", "qgis/ridge_qgis/icons/ridge16.png", "docs/images/social.png",
             "core/tests/job_dem.tif", "docs/screenshot.png", "tests/Maple Hollow Farm.gpkg"]  # fmt: skip
    found = mod.problems(files, read=lambda rel: texts[rel], private=["maple hollow", "=Job Name"])
    said = "\n".join(found)
    assert "core/tests/test_x.py:1: a path from someone's computer (/Users/realperson" in said
    assert "test_x.py:2" not in said and "/home/claude" not in said  # (made-up ones)
    assert "docs/notes.md:1: an email address (jane.doe@somefirm.com)" in said and "ridge@rdg.coop" not in said
    assert "docs/briefs/2026-01-01-x-y.md:1: a private name" in said
    assert "README.md:1: a Google Drive account's folder" in said
    assert "core/tests/test_y.py:1: a project's code in a file name (_AbCd_260821)" in said
    assert "core/tests/job_dem.tif: a data file" in said and "docs/screenshot.png: a picture" in said
    assert "tests/Maple Hollow Farm.gpkg: its name has a private name" in said
    assert not any(ok in said for ok in ("made_up.ifc", "ridge16.png", "social.png"))
    assert mod._has("=Job Name", "the Job Name here") and not mod._has("=Job Name", "the job name here")
    assert mod.problems() == []  # (the repository as it is)
