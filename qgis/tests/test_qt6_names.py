"""QGIS 4 runs on Qt 6, where Qt's flags only have their long, scoped names. Fen 261206: Ridge 0.32 would not
load in QGIS 4.4 ("type object 'Qt' has no attribute 'TextSelectableByMouse'"). The tests run on Qt 5, which
takes either name, so the plugin's code is read for the short ones."""

import re
from pathlib import Path

import ridge_qgis

# Qt's own flags written the short (Qt 5 only) way: Qt.<Name> where Name is a member of a Qt 6 enum
SHORT = re.compile(
    r"\bQt\.(TextSelectableByMouse|TextSelectableByKeyboard|TextBrowserInteraction|LinksAccessibleByMouse|"
    r"NoTextInteraction|Align(?:Left|Right|Top|Bottom|Center|HCenter|VCenter)|"
    r"(?:Checked|Unchecked|PartiallyChecked)|(?:UserRole|DisplayRole|ToolTipRole|DecorationRole|EditRole)|"
    r"(?:ItemIsEnabled|ItemIsSelectable|ItemIsEditable|ItemIsUserCheckable)|"
    r"(?:Horizontal|Vertical)|(?:LeftButton|RightButton)|(?:PointingHandCursor|ArrowCursor)|"
    r"(?:ScrollBarAlwaysOff|ScrollBarAsNeeded)|(?:RichText|PlainText)|(?:KeepAspectRatio|SmoothTransformation))\b"
)


def test_qt_flags_use_their_qt6_names():
    found = []
    for f in sorted(Path(ridge_qgis.__file__).parent.rglob("*.py")):
        if "ridge_core" in f.parts:
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if SHORT.search(line):
                found.append(f"{f.name}:{n}: {line.strip()}")
    assert not found, "Qt 5-only names (QGIS 4 can't load these):\n" + "\n".join(found)
