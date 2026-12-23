"""Help (0.104.2; the outside review of 0.102.0 found no Help: "the menu's Help has the sections menu, the tabs pie
and Copy diagnostics"): Manual, What's new, Shortcuts and Report a problem, the same in both apps.

Each is a page opened in the browser (`url(entry, app)`): written into Ridge's cache from what Ridge holds, so it
works offline and is always this version's.
* **Manual**: made from the panel's own description (`panel`: its tabs, their sections, each section's hint, each
  row's label and hover text, the Ridge menu): kept true by the same code that draws the panel, never a document
  that drifts.
* **What's new**: this version's section of the changelog and the ones before it (`CHANGELOG.md`, copied into the
  plugin by `tools/build.py`; the repository's own when run from it).
* **Shortcuts**: every key Ridge sets, in each app.
* **Report a problem**: the project's GitHub issue form, its title and body filled with the version, the app and the
  computer's system only (no file names, no names, no paths); Copy diagnostics adds the details by hand.
"""

from __future__ import annotations

import html
import platform
import re
from pathlib import Path
from urllib.parse import quote

ENTRIES = ("help_manual", "help_whats_new", "help_shortcuts", "help_report")
REPOSITORY = "https://github.com/RDG-coop/ridge"
VERSIONS_SHOWN = 5  # What's new: this version and the ones before it


def url(entry: str, app: str) -> str:
    """The address an entry opens: a page in Ridge's cache, or the issue form."""
    if entry == "help_report":
        return report_url(app)
    if entry not in ENTRIES:
        raise KeyError(entry)
    title, body = {"help_manual": ("Manual", manual), "help_whats_new": ("What's new", whats_new),
                   "help_shortcuts": ("Shortcuts", shortcuts)}[entry]  # fmt: skip
    return _page(f"{entry}-{app}.html", f"Ridge: {title}", body(app)).as_uri()


def report_url(app: str) -> str:
    from . import __version__

    body = (f"What happened, and what you expected:\n\n\n\nHow to make it happen:\n\n\n\n---\nRidge {__version__}, "
            f"{app}, {platform.system()} {platform.release()}. (Help › Copy diagnostics, then paste them here if "
            "they help: they name the project, so look them over first.)")  # fmt: skip
    return f"{REPOSITORY}/issues/new?title={quote('Ridge ' + __version__ + ': ')}&body={quote(body)}"


# ---------- the pages ----------


def manual(app: str) -> str:
    from . import __version__, panel

    out = [f"<p>Ridge {__version__}, as the panel in {html.escape(app.capitalize())} has it. Hover over anything in "
           "the panel for the same words.</p>"]  # fmt: skip
    by_key = {s.key: s for s in panel.SECTIONS}
    out.append("<h2>The Ridge menu</h2><ul>")
    for heading, entries in panel.MENU:
        names = ", ".join(html.escape(panel.menu_label(e)) for e in entries if e != "-")
        out.append(f"<li><b>{html.escape(heading)}</b>: {names}</li>")
    out.append("</ul>")
    # (0.105.24, Fen 261222: "some kind of list of these ... a table in the Manual")
    out.append("<h2>Design states: what follows them</h2>")
    out.append(
        "<p>What is in Lib is the same in every design state. What describes the site (its ground, soils, "
        "scans, context) and the tools for looking at it are the project's. Everything else is the design, "
        "and a change made in an iteration is made there only.</p>"
    )
    out.append("<table><tr><th>Tab</th><th>Section</th><th>Design states</th><th>What</th></tr>")
    for tab, tab_label in panel.TABS:
        for key in panel.TAB_SECTIONS.get(tab, ()):
            scope, what = panel.STATE_SCOPE[key]
            out.append(f"<tr><td>{html.escape(tab_label)}</td><td>{html.escape(by_key[key].title)}</td>"
                       f"<td>{html.escape(scope)}</td><td>{html.escape(what)}</td></tr>")  # fmt: skip
    out.append("</table>")
    for tab, tab_label in panel.TABS:
        out.append(f"<h2>{html.escape(tab_label)}</h2>")
        hint = panel.TAB_TIPS.get(tab, "")
        if hint:
            out.append(f"<p>{html.escape(hint)}</p>")
        for key in panel.TAB_SECTIONS.get(tab, ()):
            sec = by_key.get(key)
            if sec is None:
                continue
            out.append(_section(panel, sec, by_key, 3))
    return "\n".join(out)


def _section(panel, sec, by_key, level) -> str:
    parts = [f"<h{level}>{html.escape(sec.title)}</h{level}>"]
    if sec.hint:
        parts.append(f"<p>{html.escape(sec.hint)}</p>")
    rows = []
    for row in sec.rows:
        if row.startswith("about:"):
            text = panel.about(row)
            if text:
                parts.append(f"<p><i>{html.escape(text)}</i></p>")
            continue
        if row == "firm_fields":
            rows += [(label, tip) for _k, label, tip in panel.FIRM_ROWS]
            continue
        label, tip = panel.LABELS.get(row), panel.TIPS.get(row)
        if label and tip:
            rows.append((label, tip))
    if rows:
        parts.append("<dl>" + "".join(f"<dt>{html.escape(a)}</dt><dd>{html.escape(b)}</dd>" for a, b in rows)
                     + "</dl>")  # fmt: skip
    for child in (s for s in panel.SECTIONS if s.parent == sec.key):
        parts.append(_section(panel, child, by_key, min(level + 1, 5)))
    return "\n".join(parts)


def changelog_text() -> str:
    """The changelog: the plugin's copy, else the repository's."""
    here = Path(__file__).resolve().parent
    for f in (here / "CHANGELOG.md", here.parents[2] / "docs" / "CHANGELOG.md"):
        if f.is_file():
            return f.read_text(encoding="utf-8")
    return ""


def whats_new(app: str = "") -> str:
    from . import __version__

    text = changelog_text()
    parts = re.split(r"(?m)^## ", text)[1:]  # (each version's section, newest first)
    if not parts:
        return (f"<p>Ridge {__version__}. The list of changes isn't in this copy of Ridge: it is on "
                f'<a href="{REPOSITORY}/blob/main/docs/CHANGELOG.md">GitHub</a>.</p>')  # fmt: skip
    out = []
    for part in parts[:VERSIONS_SHOWN]:
        head, _, body = part.partition("\n")
        out.append(f"<h2>{html.escape(head.strip())}</h2>{_markdown(body)}")
    return "\n".join(out)


def shortcuts(app: str) -> str:
    from . import panel

    tabs = ("The pop-up menu: the panel's tabs by the mouse, each with its sections; a section picked is shown "
            "alone, open, in the panel (Option+3 on a Mac)")  # fmt: skip
    click = ("Click for options: click what Ridge drew to see all its settings by the cursor (right click, Esc or "
             "any other key ends it; Option+` on a Mac)")  # fmt: skip
    refresh = "Refresh: apply edits, rebuild this phase's terrain, redraw (Option+X on a Mac)"
    keys = [(panel.REFRESH_KEY, refresh), (panel.TABS_KEY, tabs), (panel.HUD_KEY, click)]
    rows = "".join(f"<tr><td><b>{html.escape(k)}</b></td><td>{html.escape(w)}</td></tr>" for k, w in keys)
    where = panel.KEYS_CHANGED_IN.get("qgis" if app.lower().startswith("q") else "blender", "the app's own settings")
    return (f"<p>The keys Ridge sets in {html.escape(app.capitalize())}. To change one: {html.escape(where)}.</p>"
            f"<table>{rows}</table>")  # fmt: skip


# ---------- writing a page ----------


def _page(name: str, title: str, body: str) -> Path:
    from .merge import user_cache_root

    folder = user_cache_root() / "help"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    f.write_text(
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title><style>"
        "body{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:52em;margin:2em auto;"
        "padding:0 1em;line-height:1.45;color:#222}h1{font-size:1.6em}h2{border-bottom:1px solid #ddd;"
        "margin-top:1.6em}dt{font-weight:600;margin-top:.5em}dd{margin-left:1.2em;color:#444}td{padding:.25em 1em"
        " .25em 0;vertical-align:top}</style></head><body>"
        f"<h1>{html.escape(title)}</h1>{body}</body></html>",
        encoding="utf-8",
    )
    return f


def _markdown(text: str) -> str:
    """The changelog's few kinds of markdown as HTML: paragraphs, bullets (indented ones joined to theirs), bold and
    code."""
    lines, items, para, out = text.strip().splitlines(), [], [], []

    def inline(s):
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", s)

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for line in lines:
        if line.startswith("- "):
            if para:
                flush()
            items.append(line[2:].strip())
        elif line.startswith("  ") and items:
            items[-1] += " " + line.strip()
        elif not line.strip():
            flush()
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out)
