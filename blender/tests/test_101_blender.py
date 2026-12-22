"""0.101.0 (Fen 261220) in Blender: the water drawn as one body, the ponds and what flows from them."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_water_is_one_object(opened, monkeypatch):  # noqa: F811
    """Fen 261220: "Its like there are two types, one that fills and one that flows and they dont match ... all one
    cohesive mesh"."""
    from ridge_blender import water_view
    from ridge_blender.ridge_core import water

    s = opened
    v = np.array([[0.0, 0, 5], [10, 0, 5], [10, 10, 5], [0, 10, 5], [20, 0, 4.5], [20, 10, 4.5]])
    t = np.array([[0, 1, 2], [0, 2, 3], [1, 4, 5], [1, 5, 2]])
    body = water.slab(v, t, v[:, 2] - 2.0)
    fake = {"water": body, "surfaces": [("Pond", v, t[:2], None, 5.0)], "channels": [(v, t[2:], None, 1.0)],
            "flows": []}  # fmt: skip
    monkeypatch.setattr(s.water, "water_drawing", lambda: fake)
    made = water_view.build(s)
    assert len(made) == 1 and made[0].name.startswith("Water")
    assert len(made[0].data.polygons) == len(body[1])
    assert not [o for o in bpy.data.objects if o.name.startswith("Water flow")]
    water_view.clear()
