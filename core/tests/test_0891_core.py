"""0.89.1: every input says what it does when hovered (Fen 261217: "check all existing hover info tool tips to
every single input, and add tool tips for anything that doesnt have ... a quick sentence what it does and a concise
description of what each option does")."""

import gc
import re
from pathlib import Path

from ridge_core import panel


def _fields():
    seen = {}
    for f in (o for o in gc.get_objects() if isinstance(o, panel.Field)):
        seen.setdefault((f.key, f.label, f.type), f)
    return list(seen.values())


def test_every_field_has_a_hover_text_of_a_sentence():
    without = sorted(f"{f.key} ({f.label})" for f in _fields() if f.type != "note" and len(f.tip.strip()) < 20)
    assert not without, without


def test_a_dropdowns_hover_text_says_what_its_options_do():
    """Those rewritten in 0.89.1: each names its options."""
    by_key = {}
    for f in _fields():
        by_key.setdefault(f.key, f)
    for key in ("PlantShow", "LineDash", "Units", "pattern", "within_direction", "AreaStatus", "cross_down", "Side"):
        f = by_key[key]
        named = [lab for _v, lab in f.choices if str(lab).split(" (")[0].lower() in f.tip.lower()]
        assert len(named) >= len(f.choices) - 1, (key, f.tip)


def test_every_button_under_a_rows_settings_has_a_hover_text():
    """Both apps give a button `TIPS[its action]`, else only its own label again."""
    src = Path(panel.__file__).parent
    acts = set()
    for path in src.glob("*.py"):
        for m in re.finditer(r"buttons\.append\(\(\s*\"([a-z_]+)\"", path.read_text(encoding="utf-8")):
            acts.add(m.group(1))
    acts |= {"landfx_import", "landfx_export", "perf_stop", "library_export", "library_import", "library_open",
             "library_save", "library_schedule", "library_landfx_tables"}  # fmt: skip
    assert len(acts) >= 20  # (0.105.16: Work out again is no longer a button)
    assert not sorted(a for a in acts if a not in panel.TIPS)
