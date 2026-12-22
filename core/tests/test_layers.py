"""Ridge Core's layers (0.104.0, the outside review of 0.102.0, R3; tools/layers.py): no new upward import, and the
list of those allowed for now only shrinks."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import layers  # noqa: E402

ALLOWED = Path(__file__).with_name("layers_allowed.txt")


def test_no_new_upward_import_and_the_allowed_list_only_shrinks():
    allowed = {
        x.strip() for x in ALLOWED.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")
    }
    now = set(layers.upward())
    new = sorted(now - allowed)
    assert not new, (
        "An import from a higher layer (tools/layers.py: kernel, terrain, features, presentation): "
        + "; ".join(new)
        + ". Move what is needed down a layer, or pass it in."
    )
    gone = sorted(allowed - now)
    assert not gone, f"No longer imported: cross these off core/tests/layers_allowed.txt: {'; '.join(gone)}"


def test_every_module_is_in_a_layer():
    for m in layers.modules():
        assert 0 <= layers.layer_of(m) <= 3, m
