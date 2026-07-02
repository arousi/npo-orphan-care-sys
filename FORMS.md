# Data-Entry & Viewing Forms

All three front-ends read **one** source of truth — `exports/forms_spec.json` — so
labels (EN/AR), field order, required flags, dropdown sources and validation stay
identical everywhere. Regenerate the spec with `python tools/build_forms_spec.py`
and validate it with `python tools/check_forms.py` (fails if a form references a
column that isn't in the canonical schema). See `NORMALIZATION_ERPNEXT_PLAN.md` §6.

Currently **13 forms**: person, contact, bank_account, family, representative,
orphan, donor, volunteer, donation, sponsorship, disbursement, assessment, document.

## 1. Excel — `kahatayn_forms.xlsx`  (macro-free, portable)
Rebuild: `python tools/build_forms_xlsx.py`

- One sheet per entity with the canonical columns as a table.
- Dropdowns: foreign-key columns validate against the linked table's ids
  (named ranges like `cities_ids`); select columns list their options.
- Grey `<fk>_name` helper columns show the name for the id you picked (read-only).
- `L_*` sheets hold the reference lists; a bilingual **Guide** sheet explains use.
- No macros, so it opens anywhere (Excel or LibreOffice) and stays canonical —
  `convert.py` can scan it just like `main.ods`.

## 2. Tkinter desktop app — `mini_db/ui/spec_forms.py`
The app builds input forms and list/detail views from the spec at runtime:
`build_form(parent, form_name, lang)` creates the widgets; `collect_record(fields)`
reads them back into a canonical `{column: value}` dict (link dropdowns shown as
`id — name` are parsed back to the id). Wired to the existing `repo/` backends
(SQLite / XLSX / ODS) and `service/` (auth, i18n, PDF, backup).

## 3. LibreOffice ODS — APSO Python macros

Two macro files:
- `mini_db/kahatayn_spec_forms.py` — generic spec-driven **Add** macros, one entry
  point per form (`form_person`, `form_orphan`, …). Each prompts field-by-field
  (showing valid options for select/link fields), validates, and appends a row to
  the correct canonical sheet.
- `mini_db/kahatayn_dashboard.py` — `build_dashboard()` (re)builds the
  `input_dashboards` sheet into a bilingual launcher: title, instructions, grouped
  section headers, and **one push-button per form**, each auto-wired to its
  `form_*` macro. Idempotent — re-run it any time to refresh the buttons.

**Deploy (on your machine — macros can't run in the sandbox):**
1. Install the **APSO** extension for LibreOffice.
2. Copy **both** macro files to the LibreOffice user scripts folder:
   - Windows: `%APPDATA%\LibreOffice\4\user\Scripts\python\`
   - Linux: `~/.config/libreoffice/4/user/Scripts/python/`
3. Open `main.ods`, then run once: *Tools > Macros > Organize Python Macros (APSO)
   > kahatayn_dashboard > build_dashboard*. The buttons appear on
   `input_dashboards`; click any to open its entry form. (No manual button
   assignment needed — `build_dashboard` wires them for you.)

The macros locate `exports/forms_spec.json` relative to the open workbook, so keep
the repo layout intact.
