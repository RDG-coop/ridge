"""Edit operations shared by every host (QGIS, Blender), always in a state.

Hosts work out *what* changed in their own terms (layer features, Blender
objects); applying those changes to the IFC goes through these functions,
so both apps behave identically.
"""

from __future__ import annotations

from . import phases, states


def delete(project, element, sid: str):
    """Delete an element in a state.

    In Base, an element no iteration refers to is removed from the IFC; one
    that iterations still refer to is made Base-invisible instead. In an
    iteration, it is hidden there only (Base is never changed)."""
    if states.is_base(project, sid) and not states._overrides(element):
        phases.remove_element(project, element)
    elif states.is_base(project, sid):
        states.make_nonstandard(project, element)
    else:
        states.set_override(project, element, sid, vis=False)
