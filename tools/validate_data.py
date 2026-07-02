"""
Validate the exported data for referential integrity and required-field coverage.
Run this before an ERPNext import to catch dangling links and missing keys early.

Checks:
  1. Referential integrity — every non-empty FK value resolves to an existing id
     in its target table (per canonical_schema.FOREIGN_KEYS).
  2. Required fields — form fields marked required in forms_spec.json are non-empty.
  3. Unique business keys — family_code / donor_code / volunteer_code / national_id
     have no duplicates.

Reads exports/data/*.json (produced by convert.py). Exits non-zero on any error.

Run:  python tools/validate_data.py
"""
import json
import sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from canonical_schema import FOREIGN_KEYS  # noqa: E402

DATA = ROOT / "exports" / "data"
UNIQUE_KEYS = {
    "families": "family_code",
    "donors": "donor_code",
    "volunteers": "volunteer_code",
    "persons": "national_id",
}


def _records(table):
    f = DATA / f"{table}.json"
    if not f.exists():
        return []
    return json.load(open(f, encoding="utf-8")).get("records", [])


def main():
    errors, checked = [], 0

    # 1) referential integrity
    for col_key, (tgt, tgt_col) in FOREIGN_KEYS.items():
        tbl, col = col_key.split(".")
        target_ids = {str(r.get(tgt_col, "")).strip() for r in _records(tgt)}
        target_ids.discard("")
        for r in _records(tbl):
            val = str(r.get(col, "")).strip()
            if val:
                checked += 1
                if val not in target_ids:
                    errors.append(f"[FK] {tbl}.{col}={val!r} has no matching {tgt}.{tgt_col}")

    # 2) required fields (from forms_spec)
    spec_path = ROOT / "exports" / "forms_spec.json"
    if spec_path.exists():
        spec = json.load(open(spec_path, encoding="utf-8"))
        for form in spec["forms"].values():
            req = [f["name"] for f in form["fields"] if f.get("required")]
            for i, r in enumerate(_records(form["table"])):
                for col in req:
                    if str(r.get(col, "")).strip() == "":
                        errors.append(f"[REQUIRED] {form['table']} row {i+1}: '{col}' empty")

    # 3) unique business keys
    for tbl, col in UNIQUE_KEYS.items():
        vals = [str(r.get(col, "")).strip() for r in _records(tbl) if str(r.get(col, "")).strip()]
        dups = [v for v, n in Counter(vals).items() if n > 1]
        if dups:
            errors.append(f"[UNIQUE] {tbl}.{col} duplicated: {dups}")

    if errors:
        print(f"DATA VALIDATION FAILED ({len(errors)} issue(s)):")
        for e in errors[:200]:
            print("  -", e)
        sys.exit(1)
    print(f"data OK — {checked} foreign-key value(s) checked, referential integrity intact, "
          f"required fields present, business keys unique")


if __name__ == "__main__":
    main()
