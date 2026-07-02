"""
Validate exports/forms_spec.json against the canonical schema:
  * every form.table exists
  * every field.name exists as a column in that table
  * every link field.target is a real table
Exit non-zero on any violation (suitable for pre-commit / CI).

Run:  python tools/check_forms.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canonical_schema import ALL_SHEETS  # noqa: E402


def main():
    spec = json.load(open(Path(__file__).resolve().parent.parent / "exports" / "forms_spec.json", encoding="utf-8"))
    errors = []
    for fname, form in spec["forms"].items():
        table = form["table"]
        if table not in ALL_SHEETS:
            errors.append(f"[{fname}] unknown table '{table}'")
            continue
        cols = set(ALL_SHEETS[table])
        for fld in form["fields"]:
            if fld["name"] not in cols:
                errors.append(f"[{fname}] field '{fld['name']}' not a column of '{table}'")
            if fld.get("type") == "link" and fld.get("target") not in ALL_SHEETS:
                errors.append(f"[{fname}] link target '{fld.get('target')}' is not a table")
    if errors:
        print("FORMS SPEC INVALID:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    nfields = sum(len(f["fields"]) for f in spec["forms"].values())
    print(f"forms_spec OK — {len(spec['forms'])} forms, {nfields} fields, all map to canonical schema")


if __name__ == "__main__":
    main()
