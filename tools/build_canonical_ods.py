"""
Rebuild main.ods to the canonical 3NF schema (see canonical_schema.py).

- Restructures every data sheet to canonical snake_case names + columns.
- Seeds lookup tables with stable integer PKs.
- Preserves the existing bilingual (EN/AR) form-label sheets untouched, so no
  label work is lost (Phase 4 rebuilds them into real forms from forms_spec.json).
- Writes a fresh workbook; the caller is responsible for backing up the old file.

Usage:  python tools/build_canonical_ods.py [SRC.ods] [OUT.ods]
"""
import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canonical_schema import ALL_SHEETS, LOOKUP_SEED   # noqa: E402

# Bilingual form/view sheets carried over verbatim (rebuilt properly in Phase 4).
FORM_SHEETS = ["view_dashboards", "input_dashboards",
               "input_Utility-المرفقات", "input_Donor-التبرع"]


def build(src="main.ods", out="main.ods"):
    src, out = Path(src), Path(out)

    # read original form sheets (raw grids) to carry them over
    carried = {}
    try:
        xls = pd.ExcelFile(src, engine="odf")
        for sh in FORM_SHEETS:
            if sh in xls.sheet_names:
                carried[sh] = xls.parse(sh, header=None)
    except Exception as e:
        print(f"  (could not read source form sheets: {e})")

    with pd.ExcelWriter(out, engine="odf") as writer:
        # 1) carried-over form/view sheets first (dashboard order)
        for sh, df in carried.items():
            safe = sh[:31]
            df.to_excel(writer, sheet_name=safe, header=False, index=False)

        # 2) canonical data sheets
        for name, cols in ALL_SHEETS.items():
            seed = LOOKUP_SEED.get(name, [])
            if seed:
                df = pd.DataFrame(seed, columns=cols[:len(seed[0])])
                # pad any missing trailing cols
                for c in cols:
                    if c not in df.columns:
                        df[c] = ""
                df = df[cols]
            else:
                df = pd.DataFrame(columns=cols)
            df.to_excel(writer, sheet_name=name[:31], index=False)

    print(f"  wrote {out} with {len(carried)} form sheets + {len(ALL_SHEETS)} data sheets")


if __name__ == "__main__":
    s = sys.argv[1] if len(sys.argv) > 1 else "main.ods"
    o = sys.argv[2] if len(sys.argv) > 2 else "main.ods"
    build(s, o)
