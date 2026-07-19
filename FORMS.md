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

## 3. LibreOffice ODS — self-contained sheet app (embedded Basic)

`main.ods` is a working data-entry app: **no APSO, no external scripts, no network.**
An embedded Basic library **`KahataynForms.Engine`** (stored inside the document) drives
everything, built by `tools/build_input_forms.py`.

**What's in the workbook**
- Four **input sheets**, organized by WORKFLOW (not by table — set by
  `SHEET_ASSIGN` in `tools/build_input_forms.py`): register a person and give
  them a role without leaving the sheet; the family workflow lives alone.
  - `input_dashboards` (people & roles) — Person, Representative (guardian),
    Orphan, Donor, Volunteer
  - `input_Family-الأسرة` — Family, Assessment
  - `input_Donor-التبرع` (money) — Donation, Sponsorship, Disbursement
  - `input_Utility-المرفقات` — Contact, Bank Account, Document
- The whole workbook is **right-to-left** and the app UI (dashboards, forms,
  buttons, guide, search) is **Arabic-only**; the DB sheets keep `english | عربي`
  column headers — code and exports key on the English token. An Arabic
  **`guide`** sheet (first tab) explains every button and rule, and the
  title+status rows are frozen so save feedback stays visible while scrolled.
- **Buttons are drawing shapes with OnClick macros, NOT form controls** — the
  ODS writer silently drops form-control shapes on RTL sheets, so real
  CommandButtons vanish on the next open (bit us once; never again).
- **Every DB sheet is readable & navigable**: styled frozen header row, zebra
  row banding, auto-fit columns, and a **بحث** button that prompts for an id or
  text and jumps to the matching row (or says it doesn't exist).
- **`search` sheet**: type a term, click **بحث** for workbook-wide results, then
  select a result row and click **فتح النتيجة** to jump straight to that record.
- **`followup` sheet (متابعة التنبيهات)** — the drill-down behind the ALERT
  counts: `RefreshView` fills it with the actual records needing attention
  (sheet, id, alert type, person/family name, reason — e.g. "بلا كفيل",
  "تقييم قديم", "كفالة تنتهي قريباً"). Select a row, click **فتح السجل** to
  jump to the record; the **المتابعة ←** button beside the dashboard's ALERTS
  section takes the operator straight here.
- Each form is a bilingual block with an `id` row and four buttons —
  **تحميل Load**, **حفظ Save**, **مسح Clear**, **⚠ حذف Delete**:
  - **Load** (the patch flow) → type an **id, a code, or a name** into the id
    cell (it has an on-select hint), click Load: the form fills with the
    record's current values. Edit any field, hit **Save** — only what you
    changed is patched; no hunting through the data sheets.
  - **Save**, `id` blank → asks "Create a NEW record?" then inserts with a fresh
    id; `id` filled → update that row (blank fields are left unchanged).
  - **Delete** → confirmed, and **blocked while other tables still reference
    the record** (the FK graph lives on the hidden `_fk_meta` sheet).
  - **Clear** → blank every input cell of that form (nothing is saved).
  - Ids come from a hidden **`_id_seq`** counter and are **never reused** after
    a delete — an old FK can never silently point at a new record.
  - Every save/delete appends a row to **`audit_log`** (table, id, action, when).
  - **Link fields** accept the target's numeric id, its code (`donor_code` /
    `family_code` / `volunteer_code`) or, for a person, `First Last` — resolved to
    the id automatically. An unresolvable link is **rejected**, never stored wrong.
  - **Input cells guide you**: select fields have a dropdown that blocks wrong
    entries, booleans a `1/0` dropdown, link fields an on-select hint (id / code /
    name), date fields a `YYYY-MM-DD` hint.
- **Computed eligibility (cascades):** `assessments.is_accepted` is **never typed**
  — it is not on the form. On every refresh the engine recomputes it for EVERY
  assessment row: `net income (5 income fields − 6 expense fields) ≤ max_net_income`
  from the **`eligibility_criteria`** sheet (row 2 is the NPO's config — seeded at
  500 LYD, edit it and every family's eligibility recascades on the next refresh).
- **`view_dashboards`** — facts computed by the Basic sub `RefreshView()` and
  written as **plain values (no formulas)**: key figures; an **ALERTS** section
  (orphans turning 18 within 6 months, orphans without a kafeel, kafalas and
  documents expiring within 60 days, families never assessed, assessments older
  than a year, donors inactive 6 months, families eligible by latest **dated**
  assessment + the live threshold); financials — **LYD-only** (non-LYD rows are
  counted in their own "excluded" alert), disbursed counts **completed only**,
  committed active kafala and pending disbursements shown separately; breakdowns
  resolved by lookup **name** (never hardcoded ids) with an "Other" residual
  bucket; and a last-6-months in/out table. Four embedded charts read those
  cells and update on every refresh. Refreshes after every Save/Delete, on open
  (`OnLoad`), and via the **تحديث Refresh** button.
  - ⚠ Direct cell edits on a DB sheet bypass the forms: the dashboard stays
    stale until the next save/open, and no validation or audit runs — use the
    forms.
  - Only the FIRST `eligibility_criteria` row is read; adding tiered rows is a
    silent no-op today.
- Hidden `_form_meta` and `_view_meta` sheets drive the engine (don't edit by hand).

**Rebuild it** (idempotent — re-run after editing `forms_spec.json` or `SHEET_ASSIGN`):
1. Start LibreOffice listening on a socket:
   `soffice --calc --accept="socket,host=localhost,port=2002;urp;" main.ods`
2. Regenerate with LibreOffice's own Python (it has the `uno` runtime):
   `"C:\LibreOffice\program\python.exe" tools/build_input_forms.py`

**Enable macros once** — the workbook contains macros, so LibreOffice prompts to enable
them on open. To stop the prompt, add the project folder as a **Trusted Location**:
*Tools ▸ Options ▸ Security ▸ Macro Security ▸ Trusted Sources ▸ Trusted File
Locations ▸ Add…* → select the repo folder. (Or set Macro Security to *Medium* and
click **Enable Macros** each open.)

**Build order:** `tools/build_canonical_ods.py` rewrites `main.ods` from the schema via
pandas and **drops the macros, buttons, dashboard values and hidden sheets**. Always run
it FIRST (schema reset), then `tools/build_input_forms.py` to re-apply the app.

> The older APSO-Python path (`mini_db/kahatayn_spec_forms.py`,
> `mini_db/kahatayn_dashboard.py`) is superseded by this embedded-Basic app and is no
> longer needed for the ODS front-end.
