"""0.79.0 in Blender (Fen 261216): Terrain Mode waits for Refresh; the HUD on by default; no scipy where Blender
loads the core."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_terrain_mode_waits_for_refresh(opened):  # noqa: F811
    """Fen 261216: "When shifting terrain mode, that should require a refresh rather than automatically doing the
    work"."""
    from ridge_blender.session import SESSION

    s = opened
    wm = bpy.context.window_manager
    drawn = {o.name: o.data.name for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:")}
    wm.ridge_terrain_mode = "draft"
    assert s.precision.terrain_mode() == "draft" and SESSION.precision.precision_pending
    after = {o.name: o.data.name for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:")}
    assert after == drawn  # (nothing drawn again until Refresh)
    assert "Refresh" in SESSION.last_result[1]
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert not SESSION.precision.precision_pending
    wm.ridge_terrain_mode = "exact"
    assert bpy.ops.ridge.refresh() == {"FINISHED"}


def test_the_hud_is_on_by_default():
    """Fen 261216: "Can we also have the HUD on by default?". 0.91.0 (Fen 261217, Click for options: "Doesnt need a
    toggle, but the correct hotkey should be displayed"): its key starts it, nothing keeps it on."""
    assert bpy.types.WindowManager.bl_rna.properties["ridge_hud_on"].default is False


def test_no_scipy_in_what_blender_loads():
    """Fen's diagnostics (261216): "No module named 'scipy' (designsurface.py:207)": Blender has no scipy, so
    nothing Blender loads of the core may import it."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "core" / "src" / "ridge_core"
    loaded = ["tin.py", "groundsource.py", "survey.py", "regrade.py", "earthworks.py",
              "background.py", "terrain_display.py", "facets.py", "hardscape.py", "sampling.py"]  # fmt: skip
    for name in loaded:
        text = (root / name).read_text()
        assert "from scipy" not in text and "import scipy" not in text, name
