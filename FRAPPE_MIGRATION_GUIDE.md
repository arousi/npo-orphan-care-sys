# From `main.ods` to a Frappe App — Migration Guide

**Decision (2026-07-20):** the system migrates to a **standalone Frappe app**
(`npo_care/`, in this repo) that depends on **frappe only** — no ERPNext, no
`frappe/non_profit`. This supersedes the ERPNext-v15 + non_profit plan in
`NORMALIZATION_ERPNEXT_PLAN.md` §5 (kept for the field-mapping reference).

Why frappe-only:

- `non_profit` covers only Donor/Donation (2 of our ~16 doctypes) and is
  minimally maintained. We copy its good ideas, not its code.
- ERPNext's real contribution would be GL accounting (Payment Entry, Mode of
  Payment). The org runs on a spreadsheet today — a plain `Disbursement`
  doctype covers the actual workflow. If real accounting is ever needed,
  ERPNext installs *alongside* `npo_care` on the same bench; nothing is lost
  by deferring.
- Everything else the plan mapped to "stock ERPNext" actually lives in the
  frappe framework itself: Contact, Address, Currency, File, User/Role,
  Workflow, Web Form, Website, Print Format, Notification, Versions.

## 1. The big picture

```
TODAY                                   TARGET
─────                                   ──────
main.ods (25 sheets)               ──►  MariaDB tables (one per DocType)
input_dashboards + UNO macros      ──►  Desk forms (auto-generated from DocTypes)
mini_db Tkinter app                ──►  Desk: lists, roles, dashboards   [RETIRED]
convert.py exports/                ──►  one-time ETL feed for import_legacy.py
documents/ file tree               ──►  File attachments / Beneficiary Document
Audit sheet + _audit_log()         ──►  Versions (automatic, per document)
followup sheet (alert counts)      ──►  Notifications + report views
PDF reports (reportlab)            ──►  Print Formats (RTL Arabic supported)
Arabic-only shape-button UI        ──►  Desk with ar locale (RTL built in)
```

## 2. Sheet → DocType mapping

All doctypes live in module **Orphan Care** inside the `npo_care` app.
Every imported doctype carries a hidden `legacy_id` holding the old integer
`id` — the cross-walk used to resolve foreign keys during import.

| ODS sheet (canonical) | Frappe target | Notes |
|---|---|---|
| `persons` + `contacts` | **Contact** (frappe core) | + custom fields `national_id`, `whatsapp`, `legacy_id` (fixtures). Phones/emails go to Contact's child tables. |
| `cities` | **City** | seeded from fixtures (Tripoli, Zawia, Misurata, Zintan, Tarhuna, Tajura) |
| `schools` | **School** | links City |
| `families` | **Family** (`FAM-YYYY-####`) | `number_of_children` is computed — see §5 |
| `representatives` | **Family Guardian** (child table of Family) | role: Father/Mother/Guardian/Relative |
| `family_members` | **Family Member** (child table of Family) | |
| `orphans` | **Beneficiary** (`ORPHAN-YYYY-####`) | name/gender/DOB/national-id denormalized from the person row |
| `donors` | **Donor** (`DON-YYYY-####`) | |
| `volunteers` | **Volunteer** (`VOL-YYYY-####`) | |
| `volunteer_activities` | **Volunteer Activity** | hours feed volunteer reports |
| `sponsorships` | **Sponsorship** (`SPON-YYYY-####`) | `sponsorship_types` lookup became the Select: Monthly/Yearly/One-time |
| `donations` | **Donation** (`DN-YYYY-#####`) | money IN; `deposit_types` lookup became the Select: Cash/Bank Transfer/Cheque |
| `disbursements` | **Disbursement** (`DSB-YYYY-#####`) | money OUT; links Sponsorship/Beneficiary/Donation |
| `assessments` | **Family Assessment** (`ASMT-YYYY-####`) | totals computed + auto-eligibility — see §5 |
| `documents` | **Beneficiary Document** | typed docs with issue/expiry dates (expiry is reportable) |
| `document_types` | Select options on Beneficiary Document | |
| `bank_accounts` | **NPO Bank Account** | named to avoid colliding with ERPNext's Bank Account if it's ever installed |
| `banks`, `bank_branches` | flattened into Data fields on NPO Bank Account | a 4-row lookup didn't earn two doctypes |
| `eligibility_criteria` | **Eligibility Criteria** (Single) | one config record |
| `employees` | **not migrated** — staff become Frappe **Users** with roles | install HRMS later if HR is ever needed |
| `system_users` | **not migrated** — recreate as Frappe **Users** | passwords were local hashes; users re-onboard |
| `audit_log` | **not migrated** — Frappe **Versions** take over | old log stays queryable in the ODS archive |

## 3. What replaces each subsystem

| Today | In Frappe | Code we keep |
|---|---|---|
| 9 `input_dashboards` forms + 16 UNO macros | Desk forms with Link fields, validation, mandatory checks | none — delete after cutover |
| `mini_db` AuthManager / 3 roles | Users + Roles: NPO Manager, NPO Staff, NPO Volunteer (fixtures) | none |
| `mini_db` PDFReportService | Print Formats | none |
| `mini_db` BackupService | `bench backup` (+ cron) | none |
| `mini_db` I18nService / Arabic UI | `ar` locale + `npo_care/translations/ar.csv` | the csv |
| `convert.py` | still used **once** — it produces the import feed | keep until cutover |
| followup/alert sheets in the ODS | Notification records (e.g. Beneficiary Document `expiry_date` < 30 days; Sponsorship `end_date` passed) + saved report filters | none |

## 4. Roles & permissions (as shipped)

| Doctype | NPO Manager | NPO Staff | NPO Volunteer |
|---|---|---|---|
| all Orphan Care doctypes | full | read/write/create | read |
| Volunteer Activity | full | read/write/create | read/write/create |
| Eligibility Criteria | full | — | — |

System Manager always has everything. Tighten per-field with Desk's
permission tools if needed (e.g. hide bank fields from volunteers).

## 5. Business logic that moved into code

The only three rules that were ever in macros — everything else is config:

1. **Assessment totals + eligibility**
   (`family_assessment.py`) — `total_income`, `total_expenses`, `net_income`
   computed on validate; `is_accepted` auto-set against the Eligibility
   Criteria single (max children, max net income). If no criteria are
   configured, the checkbox stays manual.
2. **Family child count** (`family.py` + `beneficiary.py`) — recounted on
   every Beneficiary insert/update/move/delete.
3. **Sponsorship guards** (`sponsorship.py`) — end ≥ start date; amount
   within the criteria min/max when configured.

## 6. Install (SWE runbook)

Works on any bench; SWE's existing frappe_docker setup on the VPS is fine —
`npo_care` is just another app in the image.

```bash
# 1. new site on an existing bench (MariaDB + Redis as usual)
bench new-site care.local --db-name npo_care

# 2. get + install the app (local path now; split to its own git repo later)
bench get-app /path/to/npo-orphan-care-sys/npo_care
bench --site care.local install-app npo_care
bench --site care.local migrate        # syncs doctypes + fixtures

# 3. locale & currency
bench --site care.local set-config lang ar     # or per-user language
# Desk: enable currency LYD (disabled by default in core)

# 4. users
# Desk → add Users, assign NPO Manager / NPO Staff / NPO Volunteer
```

The **Orphan Care workspace** appears in the sidebar with shortcuts to all
doctypes. Add Dashboard Charts (donations by month, active sponsorships)
via Desk — no code needed.

## 7. Data migration runbook

```bash
# in this repo — regenerate + validate the feed from the workbook
python convert.py
python tools/validate_data.py      # MUST pass before importing

# on the bench — import everything (idempotent; safe to re-run)
bench --site care.local execute npo_care.import_legacy.run \
    --kwargs "{'path': '/path/to/npo-orphan-care-sys/exports/data'}"
```

The script imports in FK order (lookups → contacts → families → volunteers/
donors → beneficiaries → bank accounts → sponsorships → donations →
disbursements → activities → assessments → documents → criteria), resolving
legacy integer ids through the `legacy_id` cross-walk. It prints a per-doctype
summary — **reconcile those counts against `exports/data/*.json` row counts**
before declaring the migration good.

Files under `documents/` are *not* uploaded automatically; each imported
Beneficiary Document keeps its legacy path in `notes` ("legacy file: …") so a
later bulk-attach pass (or manual drag-and-drop for the small volume) can
finish the job. Documents owned by non-orphan entities are skipped and
counted in the summary.

## 8. Cutover plan

1. **Parallel week:** staff enter new records in Frappe only; the ODS is
   read-only reference. Wrong-feeling forms get fixed with Customize Form,
   not code.
2. **Freeze:** re-run `convert.py` + the import once more to catch stragglers
   (idempotent — already-imported rows are skipped).
3. **Reconcile:** row counts per doctype + spot-check 5 families end-to-end
   (guardians, orphans, sponsorships, assessment history).
4. **Retire:** delete `mini_db/`, remove the UNO macros from the LibreOffice
   profile. `main.ods` + `exports/` stay in the repo as the frozen archive.
5. **Backups:** enable scheduled `bench backup` before go-live.

## 9. Deferred (deliberately)

- **ERPNext / GL accounting** — install alongside when double-entry is a real
  requirement; Disbursement rows would then generate Payment Entries.
- **HRMS** — if employee management beyond Users is ever needed.
- **Public website + donation pledge Web Form** — the designer's landing page
  (see `imgs/`) maps to frappe's Website module + a Web Form; no payment
  gateway in scope.
- **frappe-ui portal** (HRMS/CRM-style Vue frontend) — only if Desk proves
  insufficient; the designer's admin mockups map to workspace/list/dashboard
  config first.
- **In-kind donations** — needs a schema decision (unit/quantity on Donation)
  before any UI.

## 10. App layout (what was generated)

```
npo_care/                        # app root — bench get-app points here
├── pyproject.toml
├── README.md
└── npo_care/
    ├── hooks.py                 # fixtures wiring
    ├── modules.txt              # "Orphan Care"
    ├── import_legacy.py         # §7 ETL
    ├── translations/ar.csv      # Arabic labels
    ├── fixtures/                # roles, Contact custom fields, cities
    └── orphan_care/
        ├── workspace/orphan_care/
        └── doctype/             # 16 doctypes (JSON + controller each)
```

Not yet run against a live bench — first `bench migrate` on a scratch site is
the remaining verification step.
