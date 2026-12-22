"""Build the Blender test fixture from the RDG site data (run with a Python that
has rasterio and pyogrio):  python tests/make_fixture.py SITE_DIR OUT.ifc"""

import sys
from pathlib import Path
from sitecoords import E, N  # (the test site, by distance from its corner)

CORE = Path(__file__).resolve().parents[2] / "core"
sys.path.insert(0, str(CORE / "src"))
sys.path.insert(0, str(CORE / "examples"))
import shapely
from build_site import build

from ridge_core import pads, states
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh

site, out = sys.argv[1], sys.argv[2]
build(site, out, margin=150, pad_box=None, demo_iteration=False, log=lambda *a: None)
p = RidgeProject.open(out)
oe, on, oh = p.origin
pad = pads.add_pad(p, shapely.box(E(540) - oe, N(725) - on, E(610) - oe, N(775) - on), 958.9 - oh, name="House pad")
it = states.create_state(p, "Iteration 1")
refresh(p)
pads.edit_pad(p, pad, elevation_local=955.9 - oh, sid=it)
refresh(p)
p.save(out)
print("fixture", out, [s["name"] for s in states.states(p)])
