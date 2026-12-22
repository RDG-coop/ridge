"""The Kind list for objects (hardscape and entourage): plain data, no IFC library needed,
so the panel description and both apps can show it before a project is open.

Each kind names the existing IFC 4.3 class its objects become (see objects). The goal is a
short list that uses IFC's own categories well without making adding an object a chore:
Ridge guesses the kind from the object's name and "Other" is always acceptable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

OTHER = "other"


@dataclass(frozen=True)
class ObjectKind:
    """One choice in the Kind list: what people call it and the IFC class it becomes."""

    key: str
    label: str
    ifc_class: str | None  # None: the generic class of the object's chunk (CLASS_FOR_CHUNK)
    predefined_type: str | None = None  # a value of the class's own type enumeration
    object_type: str | None = None  # the name used with USERDEFINED, where the enumeration has no fit
    words: tuple = ()  # words in an object's name that suggest this kind


# The Kind list, in the order both apps show it. Every class and enumeration value is checked
# against the IFC 4.3 schema in the tests. Add a kind here and both apps offer it.
OBJECT_KINDS = (
    ObjectKind("seating", "Seating", "IfcFurniture", "CHAIR", None, ("bench", "chair", "seat", "stool")),
    ObjectKind("table", "Table", "IfcFurniture", "TABLE", None, ("table",)),
    ObjectKind("planter", "Planter", "IfcFurniture", "USERDEFINED", "PLANTER", ("planter", "pot", "raised bed")),
    ObjectKind("sign", "Sign", "IfcSign", "PICTORAL", None, ("sign", "signage", "marker")),
    ObjectKind("light", "Light", "IfcLightFixture", "POINTSOURCE", None, ("light", "lamp", "bollard light")),
    ObjectKind("stone", "Stone", "IfcGeographicElement", "USERDEFINED", "STONE", ("stone", "boulder", "rock")),
    ObjectKind("vehicle", "Vehicle", "IfcVehicle", "VEHICLEWHEELED", None, ("car", "truck", "vehicle", "tractor")),
    ObjectKind("fence", "Fence", "IfcRailing", "FENCE", None, ("fence", "gate", "railing")),
    ObjectKind("wall", "Wall", "IfcWall", "SOLIDWALL", None, ("wall",)),
    ObjectKind("steps", "Steps", "IfcStair", "STRAIGHT_RUN_STAIR", None, ("steps", "stair", "stairs")),
    ObjectKind("paving", "Paving", "IfcPavement", "USERDEFINED", "PAVING", ("paving", "patio", "path", "terrace")),
    ObjectKind("edging", "Edging", "IfcKerb", "USERDEFINED", "EDGING", ("kerb", "curb", "edging")),
    ObjectKind("structure", "Structure", "IfcBuildingElementProxy", "ELEMENT", None, ("shed", "pergola", "arbor")),
    # 0.44 (Fen 261210: placing people, "the IFC type options doesnt have an option for 'Human'"): IFC has no class
    # for people; its generic element, named HUMAN, so other IFC software still reads the file
    ObjectKind(
        "human",
        "Human",
        "IfcBuildingElementProxy",
        "USERDEFINED",
        "HUMAN",
        ("person", "people", "human", "man", "woman", "male", "female", "child", "walking", "figure"),
    ),
    ObjectKind(OTHER, "Other", None),
)


def object_kinds() -> list[tuple[str, str]]:
    """[(key, label)] for the Kind list both apps show."""
    return [(k.key, k.label) for k in OBJECT_KINDS]


def guess_kind(name: str) -> str:
    """The kind an object's name suggests ("Bench.002" -> seating), or "other"."""
    text = (name or "").lower()
    best = (0, OTHER)
    for k in OBJECT_KINDS:
        for w in k.words:
            if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text) and len(w) > best[0]:
                best = (len(w), k.key)  # the longest word wins ("bollard light" over "light")
    return best[1]
