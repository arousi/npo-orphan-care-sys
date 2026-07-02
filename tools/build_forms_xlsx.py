"""
Build kahatayn_forms.xlsx — a macro-free, portable Excel data-entry & viewing
workbook driven by exports/forms_spec.json and the canonical schema.

Layout
------
* Guide            — bilingual (EN/AR) usage notes.
* L_<lookup>       — one sheet per lookup table (id, name[, extra]); seeded.
* <entity>         — one sheet per entity, canonical columns as an Excel Table,
                     with:
                       - Data-Validation dropdowns on FK columns (valid ids via
                         named ranges) and on select columns (options).
                       - read-only helper columns "<fk>_name" (VLOOKUP) so the
                         chosen id is human-readable.
Canonical columns are preserved exactly, so convert.py can scan this workbook too.

Run:  python tools/build_forms_xlsx.py
"""
import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from canonical_schema import ALL_SHEETS, LOOKUP_SHEETS, ENTITY_SHEETS, FOREIGN_KEYS  # noqa: E402

MAXROW = 1000
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
HELP_FILL = PatternFill("solid", fgColor="E2EFDA")
TITLE_FONT = Font(bold=True, size=14, color="1F4E78")

LOOKUP_TABLES = set(LOOKUP_SHEETS)


def _load_lookups():
    """Pull current lookup rows from main.ods (falls back to empty)."""
    data = {}
    try:
        xls = pd.ExcelFile(ROOT / "main.ods", engine="odf")
        for name in LOOKUP_SHEETS:
            if name in xls.sheet_names:
                df = xls.parse(name)
                data[name] = df.fillna("").values.tolist()
    except Exception as e:
        print(f"  (lookup preload skipped: {e})")
    return data


def _style_header(ws, headers, row=1):
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=c, value=h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")


def build():
    spec = json.load(open(ROOT / "exports" / "forms_spec.json", encoding="utf-8"))
    forms = spec["forms"]
    lookups = _load_lookups()

    wb = Workbook()

    # ---- Guide sheet -------------------------------------------------------
    g = wb.active
    g.title = "Guide"
    g["A1"] = "Kahatayn — Data Entry Workbook  |  دفتر إدخال البيانات"
    g["A1"].font = TITLE_FONT
    notes = [
        "",
        "EN: Each entity has its own sheet. Enter one record per row under the blue headers.",
        "    Grey 'name' columns are automatic (they show the name for the id you picked) — do not type in them.",
        "    Cells with a dropdown arrow only accept valid values.",
        "    'L_' sheets hold reference/lookup lists (cities, banks, types…).",
        "",
        "AR: لكل كيان ورقة خاصة. أدخل سجلاً واحداً في كل صف تحت العناوين الزرقاء.",
        "    الأعمدة الرمادية (name) تلقائية وتعرض الاسم المقابل للمعرّف المختار — لا تكتب فيها.",
        "    الخلايا التي تحتوي على قائمة منسدلة تقبل القيم الصحيحة فقط.",
        "    أوراق 'L_' تحتوي القوائم المرجعية (المدن، المصارف، الأنواع…).",
        "",
        "Source of truth: exports/forms_spec.json  (see NORMALIZATION_ERPNEXT_PLAN.md §6).",
    ]
    for i, t in enumerate(notes, start=3):
        g.cell(row=i, column=1, value=t)
    g.column_dimensions["A"].width = 100

    # ---- Lookup sheets + named ranges -------------------------------------
    for name, cols in LOOKUP_SHEETS.items():
        ws = wb.create_sheet(f"L_{name}"[:31])
        _style_header(ws, cols)
        for r, row in enumerate(lookups.get(name, []), start=2):
            for c, val in enumerate(row[:len(cols)], start=1):
                ws.cell(row=r, column=c, value=val)
        # named ranges: <name>_ids (col A) and <name>_names (col B if present)
        sheet_q = f"'L_{name}'" if " " in name else f"L_{name}"
        wb.defined_names.add(DefinedName(f"{name}_ids",
                             attr_text=f"{sheet_q}!$A$2:$A${MAXROW}"))
        if len(cols) >= 2 and cols[1] == "name":
            wb.defined_names.add(DefinedName(f"{name}_names",
                                 attr_text=f"{sheet_q}!$B$2:$B${MAXROW}"))
        for c in range(1, len(cols) + 1):
            ws.column_dimensions[get_column_letter(c)].width = 16

    # ---- Entity sheets + named ranges for their ids -----------------------
    for name, cols in ENTITY_SHEETS.items():
        ws = wb.create_sheet(name[:31])
        wb.defined_names.add(DefinedName(f"{name}_ids", attr_text=f"{name}!$A$2:$A${MAXROW}"))

    # ---- Fill entity sheets: headers, validations, helpers ----------------
    # index select-options by (form.table, field)
    select_opts = {}
    fk_by_col = {}
    for form in forms.values():
        t = form["table"]
        for fld in form["fields"]:
            if fld.get("type") == "select" and fld.get("options"):
                select_opts[(t, fld["name"])] = fld["options"]

    for col_key, (tgt, _) in FOREIGN_KEYS.items():
        tbl, col = col_key.split(".")
        fk_by_col[(tbl, col)] = tgt

    for name, cols in ENTITY_SHEETS.items():
        ws = wb[name[:31]]
        _style_header(ws, cols)

        # helper "<fk>_name" columns to the right (after a gap)
        helper_start = len(cols) + 2
        helper_cols = []
        for col in cols:
            tgt = fk_by_col.get((name, col))
            if tgt and tgt in LOOKUP_TABLES:
                helper_cols.append((col, tgt))

        for hi, (col, tgt) in enumerate(helper_cols):
            hcol = helper_start + hi
            hc = ws.cell(row=1, column=hcol, value=f"{col}_name")
            hc.fill = HELP_FILL
            hc.font = Font(italic=True)
            src_col = cols.index(col) + 1           # the *_id column position
            src_letter = get_column_letter(src_col)
            sheet_q = f"'L_{tgt}'"
            for r in range(2, 60):                  # prefill formulas for first rows
                f = (f'=IFERROR(VLOOKUP({src_letter}{r},{sheet_q}!$A${2}:$B${MAXROW},2,FALSE),"")')
                ws.cell(row=r, column=hcol, value=f)

        # data validations
        for ci, col in enumerate(cols, start=1):
            letter = get_column_letter(ci)
            rng = f"{letter}2:{letter}{MAXROW}"
            tgt = fk_by_col.get((name, col))
            if tgt:
                dv = DataValidation(type="list", formula1=f"={tgt}_ids", allow_blank=True,
                                    showDropDown=False)
                dv.error = f"Pick a valid id from {tgt}"
                dv.prompt = f"Choose {tgt} id"
                ws.add_data_validation(dv); dv.add(rng)
            elif (name, col) in select_opts:
                opts = ",".join(select_opts[(name, col)])
                dv = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True,
                                    showDropDown=False)
                ws.add_data_validation(dv); dv.add(rng)

        ws.freeze_panes = "A2"
        for c in range(1, len(cols) + 1):
            ws.column_dimensions[get_column_letter(c)].width = 15

    out = ROOT / "kahatayn_forms.xlsx"
    wb.save(out)
    print(f"wrote {out} — {len(wb.sheetnames)} sheets")
    return out


if __name__ == "__main__":
    build()
