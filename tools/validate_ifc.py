"""Check an IFC the way buildingSMART's Validation Service does (validate.buildingsmart.org),
on this computer: the schema (IfcOpenShell's validator, with the schema's WHERE rules) and
buildingSMART's normative rules (their ifc-gherkin-rules repository, run with behave).

    python tools/validate_ifc.py FILE.ifc [--rules PATH_TO_ifc-gherkin-rules] [--json OUT.json]

The gherkin rules need their own Python environment (see docs/DEVELOPMENT.md, "Validating IFC
files"); without --rules (or RIDGE_GHERKIN_RULES) only the schema is checked. Prints each problem
with the rule's code and the element; exits 1 when there is an error (warnings are listed only).
"""

from __future__ import annotations

import collections
import importlib
import json
import os
import shutil
import sys
import tempfile


def schema_errors(path) -> list[str]:
    """The file against the IFC schema, WHERE rules included (IfcOpenShell's validator)."""
    import ifcopenshell
    import ifcopenshell.validate

    class Collect:
        def __init__(self):
            self.lines = []

        def error(self, msg, *a, **k):
            # the validator logs as Python's logging does: a pattern and its values (0.23.2: only
            # the pattern was kept, so every problem printed as "%s")
            try:
                self.lines.append(str(msg) % a if a else str(msg))
            except (TypeError, ValueError):
                self.lines.append(" ".join(str(x) for x in (msg, *a)))

        warning = info = debug = error

    log = Collect()
    ifcopenshell.validate.validate(ifcopenshell.open(str(path)), log, express_rules=True)
    return log.lines


def gherkin_outcomes(path, rules) -> list[dict]:
    """buildingSMART's normative rules (WARNING and ERROR outcomes only)."""
    rules = os.path.abspath(rules)
    sys.path.insert(0, os.path.dirname(rules))
    main = importlib.import_module(os.path.basename(rules) + ".main")
    tmp = tempfile.mkdtemp()
    try:  # (in testing mode the rules read a rule code from a file name with dashes: none here)
        dst = os.path.join(tmp, "ridgefile.ifc")
        shutil.copyfile(path, dst)
        out = list(main.run(dst, execution_mode=main.ExecutionMode.TESTING))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return [o for o in out if o.get("severity") in ("WARNING", "ERROR")]


def main(argv) -> int:
    args = [a for a in argv if not a.startswith("--")]
    rules = os.environ.get("RIDGE_GHERKIN_RULES", "")
    if "--rules" in argv:
        rules = argv[argv.index("--rules") + 1]
        args.remove(rules)
    out_json = ""
    if "--json" in argv:
        out_json = argv[argv.index("--json") + 1]
        args.remove(out_json)
    path = args[0]
    errors = 0
    lines = schema_errors(path)
    print(f"Schema: {len(lines)} problem(s)")
    for line in lines[:50]:
        print("  ", line)
    errors += len(lines)
    if rules:
        found = gherkin_outcomes(path, rules)
        by_rule = collections.defaultdict(list)
        for o in found:
            by_rule[(o["severity"], o["feature"])].append(o)
        print(f"buildingSMART rules: {len(found)} outcome(s) to look at")
        for (sev, feature), items in sorted(by_rule.items()):
            print(f"  {sev}: {feature} ({len(items)})")
            for o in items[:3]:
                print("     ", o.get("instance_id"), "expected:", json.dumps(o.get("expected"))[:160])
            errors += sev == "ERROR"
        if out_json:  # every outcome to look at, for tests and tools
            with open(out_json, "w") as fh:
                json.dump(found, fh, default=str)
    else:
        print("buildingSMART rules: not run (give --rules or set RIDGE_GHERKIN_RULES)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
