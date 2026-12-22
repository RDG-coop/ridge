"""0.89.1 in Blender: every setting and every button of Ridge says what it does when hovered."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_every_ridge_setting_and_button_has_a_hover_text(opened):  # noqa: F811
    """Fen 261217: "check all existing hover info tool tips to every single input, and add tool tips for anything
    that doesnt have"."""
    missing = []
    for owner in (bpy.types.Scene, bpy.types.WindowManager, bpy.types.Object):
        for prop in owner.bl_rna.properties:
            shown = not prop.is_hidden and prop.type not in ("POINTER", "COLLECTION")
            shown = shown and not prop.identifier.endswith("_index")  # (which row of a list is picked: no input)
            if prop.identifier.startswith("ridge_") and shown and not prop.description.strip():
                missing.append(f"{owner.__name__}.{prop.identifier} ({prop.name})")
    import ridge_blender

    seen = set()
    for mod in (m for n, m in sorted(vars(ridge_blender).items()) if getattr(m, "__name__", "").startswith("ridge_")):
        for cls in vars(mod).values():
            if isinstance(cls, type) and issubclass(cls, bpy.types.Operator) and cls.__name__.startswith("RIDGE_OT_"):
                seen.add(cls)
    import sys

    for name, mod in list(sys.modules.items()):
        if name.startswith("ridge_blender.") and "ridge_core" not in name:
            for cls in vars(mod).values():
                if (
                    isinstance(cls, type)
                    and issubclass(cls, bpy.types.Operator)
                    and cls.__name__.startswith("RIDGE_OT_")
                ):
                    seen.add(cls)
    assert len(seen) > 100
    for cls in seen:  # (Blender shows bl_description, else the class's own text; description() where it depends)
        said = getattr(cls, "bl_description", "") or (cls.__doc__ or "")
        if not said.strip() and "description" not in vars(cls):
            missing.append(f"{cls.__name__} ({getattr(cls, 'bl_label', '')})")
    assert not missing, f"{len(missing)} without a hover text:\n" + "\n".join(sorted(missing))
