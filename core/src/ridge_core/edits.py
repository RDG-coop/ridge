"""Edit operations shared by every host (QGIS, Blender), always in a state.

Hosts work out *what* changed in their own terms (layer features, Blender
objects); applying those changes to the IFC goes through these functions,
so both apps behave identically.
"""

from __future__ import annotations

from . import phases, states

# What a kind of element does when one of an earlier phase is deleted in a later phase's Base (0.105.52): functions
# (project, element, the later phase's id) -> whether it was dealt with. Plants register theirs (`plants`).
CARRIED = []


def delete(project, element, sid: str):
    """Delete an element in a state.

    In Base, an element no iteration refers to is removed from the IFC; one
    that iterations still refer to is made Base-invisible instead. In an
    iteration, it is hidden there only (Base is never changed).

    0.105.52: an element of an earlier phase that carries into this one (an existing tree, shown in Proposed) is
    never taken out of its own phase from here: in this phase's Base a plant is given the status Remove from this
    phase on (as a clearing does); in an iteration it is hidden there only."""
    pe = phases.phase_of(project, element)
    ps = phases.phase_of_state(project, sid)
    if pe is not None and pe != ps and phases.carries_forward(element) and states.is_base(project, sid):
        # (what a kind does instead is its own module's, a layer above this one: `CARRIED`)
        if any(taken(project, element, ps) for taken in CARRIED):
            return
        # 0.105.55 (Fen 261224: "if you manually delete ... an object in a phase after it was created ... it becomes
        # demolished in that phase, and still exists in prior phases it was created in, but if you manually delete
        # in the phase it was created in, it outright deleted"): every other built thing is demolished from here on
        if states.is_standard(project, element) and ps in phases.can_demolish_in(project, element):
            phases.set_demolished(project, element, ps)
            return
    if states.is_base(project, sid) and not states._overrides(element):
        phases.remove_element(project, element)
    elif states.is_base(project, sid):
        states.make_nonstandard(project, element)
    else:
        states.set_override(project, element, sid, vis=False)
