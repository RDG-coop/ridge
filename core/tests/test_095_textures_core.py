"""0.95.0 (Fen 261218): photo-real textures. "Textures can be under Lib, and their applications would be throughout.
Terrain texture assignments under terrain, planting areas under planting, hardscape under hardscape." Downloaded once
(here a stand-in for Poly Haven: nothing is fetched by the tests), kept outside the IFC; where they are used kept in
it; the terrain by the season blended across each change."""

import json

import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import hardscape, listkinds, panel, plantlife, textures


def _fake_polyhaven(calls):
    def get(url, timeout=60.0):
        calls.append(url)
        if "/files/" in url:
            ident = url.rsplit("/", 1)[1]
            maps = {"Diffuse": "diff", "nor_gl": "nor_gl", "Rough": "rough", "Displacement": "disp"}
            return json.dumps({k: {"1k": {"jpg": {"url": f"https://dl.polyhaven.org/{ident}_{v}_1k.jpg"}}}
                               for k, v in maps.items()}).encode()  # fmt: skip
        if "/info/" in url:
            return json.dumps({"name": "Made up", "dimensions": [2500, 2500], "authors": {"Someone": "All"}}).encode()
        return b"\xff\xd8 not really a jpeg"

    return get


def test_a_texture_is_downloaded_once(tmp_path):
    calls = []
    m = textures.fetch("lawn", tmp_path, get=_fake_polyhaven(calls))
    assert set(m) == {"color", "normal", "roughness", "displacement", "size_m"} and m["size_m"] == 2.5
    assert m["color"].read_bytes().startswith(b"\xff\xd8")
    n = len(calls)
    assert textures.fetch("lawn", tmp_path, get=_fake_polyhaven(calls)) == m and len(calls) == n  # (once)
    meta = json.loads((textures.path_of("lawn", tmp_path) / "meta.json").read_text(encoding="utf-8"))
    assert meta["licence"] == "CC0" and meta["source"] == "polyhaven" and meta["id"] == "leafy_grass"
    with pytest.raises(textures.TextureError):
        textures.entry("nothing")


def test_where_they_are_used_and_the_seasons(flat):  # noqa: F811
    p = flat
    assert textures.terrain(p) == "" and textures.used(p) == []
    textures.set_terrain(p, textures.BY_SEASON)
    assert textures.used(p) == ["lawn", "leaf_litter", "dormant", "mud"]
    summer = textures.season_weights(p, plantlife.day_of_year("0715"))
    assert summer == {"lawn": 1.0}
    near = textures.season_weights(p, plantlife.day_of_year("1013"))  # (a week before leaf fall: half way)
    assert near["lawn"] == pytest.approx(0.5) and near["leaf_litter"] == pytest.approx(0.5)
    assert textures.season_weights(p, plantlife.day_of_year("0101")) == {"dormant": 1.0}
    assert textures.season_weights(p, plantlife.day_of_year("0401")) == {"mud": 1.0}
    textures.set_season(p, "DormantLook", "meadow")
    assert textures.season_weights(p, 1) == {"meadow": 1.0}
    patio = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    textures.set_of(p, "Hardscape", patio.GlobalId, "pavers")
    assert textures.of(p, "Hardscape", patio.GlobalId) == "pavers" and "pavers" in textures.used(p)
    textures.set_of(p, "Hardscape", patio.GlobalId, "")
    assert textures.of(p, "Hardscape", patio.GlobalId) == ""


def test_the_panels_of_textures(flat):  # noqa: F811
    from test_grading import _session

    p = flat
    s = _session(p)
    assert (
        panel.TAB_SECTIONS["lib"][-2:] == ("textures", "vehicles")
        and "terrain_texture" in panel.section("terrain").rows
    )
    assert panel.ROW_APPS["terrain_texture"] == ("blender",)
    rows = s.kept_items("textures")
    assert [r.id for r in rows] == [e.key for e in textures.CATALOGUE]
    v = s.kept_options("textures", "snow")
    assert [a for a, _l in v.buttons] == ["texture_fetch", "texture_fetch_used"] and "CC0" in v.lines[0]
    assert [r.id for r in s.kept_items("seasons")] == ["snow", "ground"]
    g = s.kept_options("seasons", "ground")
    assert [f.key for f, _v in g.fields][:2] == ["GreenUp", "GreenUpLook"]
    s.kept_set_option("seasons", "ground", "GreenUp", "0501")
    assert textures.season_settings(p)["GreenUp"] == "0501"
    patio = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    v = s.hardscape.hardscape_options(patio.GlobalId)
    assert v.fields[-1][0].key == "HardscapeTexture" and v.fields[-1][1] == ""
    s.hardscape.set_hardscape_option(patio.GlobalId, "HardscapeTexture", "brick")
    assert s.hardscape.hardscape_options(patio.GlobalId).fields[-1][1] == "brick"
    s.planting.set_terrain_texture("lawn")
    assert textures.terrain(p) == "lawn"
    assert listkinds.get("textures").renamable is False
