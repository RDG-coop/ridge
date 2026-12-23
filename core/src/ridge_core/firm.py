"""The firm whose work a project is (0.104.2, Fen 261220: "please make the address and other info a setting in
General"): its name, address, phone, email and website, and the author's name, written into every IFC Ridge saves.

Where they are kept: the firm's in the office library's folder when one is set (`Ridge firm.json`, beside the plant
library's tables: the office types it once), else on this computer; the author's on this computer (each person's
own; empty: "Your name"). Never in the repository, never built into Ridge.

What is written, at each save (`housekeeping.tidy`): the header's organization and author; the firm as an
IfcOrganization with its postal and telecom addresses, acting for the project (an IfcActor assigned to the IfcProject,
its role "Landscape design"). A setting left empty writes nothing and takes nothing out: a file saved on a computer
without the firm keeps the firm it had. The header's originating system stays the software's own maker
("Regenerative Design Group - Ridge - <version>"), which is who made Ridge, not whose work the file is.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import log

FIELDS = ("Name", "Address", "Phone", "Email", "Website")  # the firm's (the office's)
AUTHOR = "Author"  # each person's own
FILE = "Ridge firm.json"
ACTOR = "Ridge firm"  # the IfcActor's ObjectType: how Ridge finds its own
ROLE = "Landscape design"


def _office_file() -> Path | None:
    from . import plantlibrary

    folder = plantlibrary.folder_setting()
    return Path(folder) / FILE if folder else None


def _local_file() -> Path:
    from .merge import user_cache_root

    return user_cache_root() / "firm.json"


def _read(f: Path | None) -> dict:
    if f is None or not f.is_file():
        return {}
    try:
        got = json.loads(f.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError) as e:
        log.caught(e, f"reading the firm's details ({f.name})")
        return {}


def where() -> str:
    """Where the firm's details are kept, in words."""
    f = _office_file()
    return f"the office library's folder ({f.parent})" if f is not None else "this computer"


def get() -> dict:
    """{field: value} for FIELDS and AUTHOR, "" where not set."""
    office = _office_file()
    firm = _read(office) if office is not None else _read(_local_file())
    out = {k: str(firm.get(k) or "").strip() for k in FIELDS}
    out[AUTHOR] = str(_read(_local_file()).get(AUTHOR) or "").strip()
    return out


def author() -> str:
    """The author's name: the one set here, else "Your name" (team.my_name) when that was set by the person."""
    from . import team

    got = get()[AUTHOR]
    if got:
        return got
    try:
        return str(json.loads(team._settings_file().read_text(encoding="utf-8")).get("name") or "").strip()
    except (OSError, ValueError):
        return ""


def set_value(key: str, value) -> str:
    """Keep one field; says where it was kept."""
    if key not in FIELDS and key != AUTHOR:
        raise KeyError(key)
    value = str(value or "").strip()[:300]
    f = _local_file() if key == AUTHOR else (_office_file() or _local_file())
    cur = _read(f) if f.is_file() else {}
    cur[key] = value
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(cur, indent=1), encoding="utf-8")
    return f"{key} kept on this computer" if key == AUTHOR else f"The firm's {key.lower()} kept in {where()}"


# ---------- into the IFC ----------


def _lines(text: str) -> list[str]:
    return [s.strip() for s in str(text or "").replace(";", "\n").split("\n") if s.strip()]


def write(project) -> int:
    """The firm and the author into the project's IFC (at save). Returns how many things were changed: none when they
    are as set, or nothing is set."""
    m = project.model
    d = get()
    changed = 0
    who = author()
    h = m.header.file_name
    if who and tuple(h.author or ()) != (who,):
        h.author = (who,)
        changed += 1
    if not d["Name"]:
        return changed
    if tuple(h.organization or ()) != (d["Name"],):
        h.organization = (d["Name"],)
        changed += 1
    actor = next((a for a in m.by_type("IfcActor") if a.ObjectType == ACTOR), None)
    want = _wanted(d)
    if actor is not None and _has(actor.TheActor, want):
        return changed
    org = m.create_entity("IfcOrganization", Name=d["Name"], Addresses=_addresses(m, d) or None)
    if actor is None:
        import ifcopenshell.guid

        actor = m.create_entity(
            "IfcActor", GlobalId=ifcopenshell.guid.new(), Name=d["Name"], ObjectType=ACTOR, TheActor=org
        )
        role = m.create_entity("IfcActorRole", Role="USERDEFINED", UserDefinedRole=ROLE)
        m.create_entity(
            "IfcRelAssignsToActor",
            GlobalId=ifcopenshell.guid.new(),
            RelatedObjects=[project.ifc_project],
            RelatingActor=actor,
            ActingRole=role,
        )
    else:
        old = actor.TheActor
        actor.TheActor, actor.Name = org, d["Name"]
        if old is not None and not m.get_inverse(old):  # (the firm as it was, and its addresses no one else uses)
            gone = list(old.Addresses or ())
            m.remove(old)
            for a in gone:
                if not m.get_inverse(a):
                    m.remove(a)
    return changed + 1


def _wanted(d) -> tuple:
    return (d["Name"], tuple(_lines(d["Address"])), d["Phone"], d["Email"], d["Website"])


def _has(org, want) -> bool:
    if org is None or not org.is_a("IfcOrganization"):
        return False
    post = next((a for a in org.Addresses or () if a.is_a("IfcPostalAddress")), None)
    tel = next((a for a in org.Addresses or () if a.is_a("IfcTelecomAddress")), None)
    got = (
        org.Name or "",
        tuple(post.AddressLines or ()) if post is not None else (),
        ((tel.TelephoneNumbers or ("",))[0] if tel is not None else "") or "",
        ((tel.ElectronicMailAddresses or ("",))[0] if tel is not None else "") or "",
        (tel.WWWHomePageURL if tel is not None else "") or "",
    )
    return got == want


def _addresses(m, d) -> list:
    out = []
    lines = _lines(d["Address"])
    if lines:
        out.append(m.create_entity("IfcPostalAddress", Purpose="OFFICE", AddressLines=lines))
    if d["Phone"] or d["Email"] or d["Website"]:
        out.append(
            m.create_entity(
                "IfcTelecomAddress",
                Purpose="OFFICE",
                TelephoneNumbers=[d["Phone"]] if d["Phone"] else None,
                ElectronicMailAddresses=[d["Email"]] if d["Email"] else None,
                WWWHomePageURL=d["Website"] or None,
            )
        )
    return out


def in_file(project) -> dict:
    """The firm as the IFC has it ({field: value}; empty when there is none): for the panel and the tests."""
    actor = next((a for a in project.model.by_type("IfcActor") if a.ObjectType == ACTOR), None)
    org = actor.TheActor if actor is not None else None
    if org is None:
        return {}
    post = next((a for a in org.Addresses or () if a.is_a("IfcPostalAddress")), None)
    tel = next((a for a in org.Addresses or () if a.is_a("IfcTelecomAddress")), None)
    return {
        "Name": org.Name or "",
        "Address": "; ".join(post.AddressLines or ()) if post is not None else "",
        "Phone": ((tel.TelephoneNumbers or ("",))[0] or "") if tel is not None else "",
        "Email": ((tel.ElectronicMailAddresses or ("",))[0] or "") if tel is not None else "",
        "Website": (tel.WWWHomePageURL or "") if tel is not None else "",
    }
