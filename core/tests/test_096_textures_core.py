"""0.96.0 (Fen 261219): Terrain › Texture as None, Material or By the season; a look is Ridge's texture or a material
of the person's own; an own material switches on its day, Ridge's blend; Ridge's repeats broken up unless turned off.
"""

import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import plantlife, textures


def test_none_material_and_the_season(flat):  # noqa: F811
    p = flat
    assert textures.terrain_mode(p) == "" and textures.terrain_ref(p) == "lawn" and textures.anti_tiling(p)
    textures.set_terrain(p, textures.MATERIAL)
    assert textures.terrain(p) == "lawn" and textures.terrain_mode(p) == textures.MATERIAL
    textures.set_terrain(p, "material:Office lawn")
    assert textures.is_material(textures.terrain(p)) and textures.ref_label(textures.terrain(p)) == "Office lawn"
    assert textures.used(p) == []  # (nothing of Ridge's to download)
    textures.set_terrain(p, textures.BY_SEASON)
    textures.set_terrain(p, textures.MATERIAL)  # (the one last chosen comes back)
    assert textures.terrain(p) == "material:Office lawn"
    with pytest.raises(textures.TextureError):
        textures.set_terrain(p, "material:  ")
    textures.set_anti_tiling(p, False)
    assert not textures.anti_tiling(p)


def test_an_own_material_switches_on_its_day(flat):  # noqa: F811
    p = flat
    textures.set_terrain(p, textures.BY_SEASON)
    textures.set_season(p, "LeafFallLook", "material:Fall mix")
    week_before = plantlife.day_of_year("1013")
    assert textures.season_weights(p, week_before) == {"lawn": 1.0}  # (no blend into an own material)
    assert textures.season_weights(p, plantlife.day_of_year("1020")) == {"material:Fall mix": 1.0}
    assert textures.season_weights(p, plantlife.day_of_year("1105")) == {"material:Fall mix": 1.0}
    assert textures.used(p) == ["lawn", "dormant", "mud"]
    textures.set_season(p, "LeafFallLook", "leaf_litter")
    near = textures.season_weights(p, week_before)
    assert near["lawn"] == pytest.approx(0.5)  # (Ridge's two still blend)


def test_the_seasons_options_show_an_own_material(flat):  # noqa: F811
    from test_grading import _session

    p = flat
    s = _session(p)
    s.kept_set_option("seasons", "ground", "ThawLook", "material:Spring mud")
    v = s.kept_options("seasons", "ground")
    f, val = next((f, v) for f, v in v.fields if f.key == "ThawLook")
    assert val == "material:Spring mud" and ("material:Spring mud", "Spring mud") in f.choices
    assert "switches on its day" in " ".join(v.lines)
