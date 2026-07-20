# Normalization & ERPNext Migration Plan

**Project:** NPO Orphan Care System (`arousi/npo-orphan-care-sys`)
**Purpose:** Bring the data model to high (3NF) normalization, reconcile the two divergent
subsystems into one canonical schema, add data-entry/viewing forms across ODS, Excel and
Tkinter, and prepare a clean migration path into an **ERPNext / Frappe Non-Profit (NGO)**
customization.
**Status:** Plan — for review before implementation.
**Last updated:** 2026-07-02

> **Decision update (2026-07-20):** the Frappe target changed from
> "ERPNext v15 + non_profit app" to a **standalone frappe-only app** —
> scaffolded at [`npo_care/`](npo_care/), documented in
> [`FRAPPE_MIGRATION_GUIDE.md`](FRAPPE_MIGRATION_GUIDE.md). §5's field
> mappings remain valid as the DocType reference; the non_profit dependency
> and ERPNext accounting DocTypes are dropped/deferred.

---

## 1. Executive summary

The project currently carries **two data models that have drifted apart**:

1. **`main.ods`** — 23 data tables + form/view sheets. This is the richer *financial/family*
   model (Deposits, Payments, Banks, Sponsorships tied to donors, eligibility `criteria`).
2. **`mini_db/models/models.py`** — SQLAlchemy ORM. This is the richer *program/volunteer*
   model (Volunteer, VolunteerActivity, SystemUser, expense breakdown on Assessment) but
   **lacks** Deposits, Payments, Banks, and models Sponsorship against *volunteers* rather
   than *donors*.

Before ERPNext migration we must (a) fix normalization defects, (b) **merge both models into
one canonical schema**, and (c) name things the way ERPNext expects so the later import is
mechanical rather than a redesign.

The good news: ERPNext's Non-Profit app already provides stock DocTypes for **Donor, Donation,
Volunteer, Member/Membership, Chapter, Grant Application**, and core Frappe provides **Contact,
Address, Bank, Bank Account, Mode of Payment, Payment Entry, User, Territory**. The
orphan-care-specific concepts (**Orphan/Beneficiary, Family, Family Assessment, Sponsorship,
School, Eligibility Criteria**) have no stock equivalent and become **custom DocTypes** — which
is exactly the "NGO customization" the migration will build.

---

## 2. Current state

### 2.1 `main.ods` tables (source of truth for data today)

| Table | Key columns | Notes |
|---|---|---|
| Persons | id, first/middle/last_name, gender, birth_date, national_id, **contact_id**, city_id, **bank_account-id** | Core identity. |
| Contact | id, primary_phone, phone2, address, whatsapp | 1-1 with Persons. |
| Employees | id, person_id, role, notes | Staff. |
| Reps | id, person_id, family_id, notes | Guardians. |
| Families | id, status, **rep_id**, number_of_children, notes | |
| Family_member | id, family_id, person_id, notes | Link table. |
| Orphans | id, person_id, family_id, school_id, health, is_adult, rep_id, **sponsorhip_id**, notes, is_active | |
| Donors | id, person_id, **Column_2**, status, notes | |
| Deposits | id, donor_id, amount, currency, date_deposited, type_id, reference, notes | Money **in**. |
| Payments | id, donor_id, orphan_id, sponsorship_id, amount, payment_date, method, reference_number, status, type | Money **out/allocation**. |
| Sponsorships | id, orphan_id, family_id, donor_id, start_date, end_date, type_id, status, deposit_id | |
| Assessments | id, family_id, rep_id, date, salary, side_income, gov_support_daman/tadamun/child, rent, total_income, net_income, is_accepted | Means test. |
| Documents | id, type_id, path, issue_date, expiry_date, reference, notes | No owner FK. |
| Bank_account | id, number, iban, person_id | |
| Banks | id, name | 10 rows (Jumhurya, Islamic, Nuran, NCB…). |
| Bank Branches | id, name, location, bank_id | 9 rows. |
| Schools | id, name, city_id | |
| City | id, name | 6 rows (Tripoli, Zawia, Misurata, Zintan, Tarhuna, Tajura). |
| criteria | id, number_of_children, net_income, min_amount, max_amount | Eligibility bands. |
| deposit type | id, name, is_recurring, notes | cash / bank transfer. |
| document type | id, name | National ID, Passport, Medical Report, Death/Birth Certificate. |
| spons_type | id, type | yearly / monthly / 1-time. |
| Audit | id, created_at, created_by, updated_at, updated_by, table_name, action, reason | Manual audit log. |

### 2.2 Divergences between `main.ods` and the SQLAlchemy models

| Concept | `main.ods` | `mini_db` models | Resolution |
|---|---|---|---|
| Sponsorship counterparty | Donor (+ deposit) | Volunteer | **Keep both roles**: a sponsorship has a *funding donor* and an optional *assigned volunteer*. |
| Volunteers | absent (only under `documents/_System`) | `Volunteer`, `VolunteerActivity` | **Adopt** into canonical schema. |
| System users / auth | absent | `SystemUser` | **Adopt** (→ maps to ERPNext `User`). |
| Deposits / Payments / Banks | present | absent | **Adopt** from ODS. |
| Assessment expenses | rent only | full breakdown (utilities, food, education, health, other) | **Adopt** the full breakdown. |
| Contact fields | primary_phone, phone2, whatsapp, address | phone, email, address | **Union**: phone, phone2, whatsapp, email, address. |
| Family representative | `Families.rep_id` (one) | `Representative(person, family, role)` (many) | **Adopt many** (a family can have father+mother+guardian). |

---

## 3. Normalization audit (defects to fix)

1. **Bidirectional / redundant foreign keys.**
   - `Persons.contact_id` ↔ `Contact` has no back-ref today, but `Persons.bank_account-id` **and**
     `Bank_account.person_id` both exist → keep only `Bank_account.person_id` (a person can have
     several accounts; storing one account id on Persons is wrong and redundant).
   - `Families.rep_id` **and** `Reps.family_id` → keep only `Reps.family_id`.
   - `Orphans.sponsorhip_id` duplicates the `Sponsorships.orphan_id` relationship and cannot
     represent more than one sponsorship per orphan → **drop it** (the FK lives on Sponsorship).

2. **Derived/computed columns stored as data (transitive dependency, 3NF violation).**
   `Assessments.total_income`, `net_income` (and `total_expenses`) are computable from their
   components → mark as **computed** (formula in sheets / read-only in app / not migrated as
   stored fields).

3. **Junk / placeholder columns.** `Donors.Column_2` → remove.

4. **Typos that will break the import.** `sponsorhip_id`, alias `"sponsorhip"` in `convert.py`'s
   `FK_ALIASES` → correct to `sponsorship`.

5. **Naming inconsistencies.**
   - Table names mix singular/plural and contain spaces: `Contact`, `Reps`, `deposit type`,
     `document type`, `Bank Branches`, `spons_type`. → standardize to snake_case, no spaces
     (`contacts`, `representatives`, `deposit_types`, `document_types`, `bank_branches`,
     `sponsorship_types`).
   - Column `bank_account-id` uses a hyphen → `bank_account_id` (then removed per §3.1).

6. **Overlapping money semantics.** `Deposits` (inflow from donor) and `Payments` (outflow /
   allocation to orphan) overlap in fields and intent. → **Separate cleanly**: `donations`
   (inflow) and `disbursements` (outflow), each with its own type list. `Sponsorships.deposit_id`
   becomes the link from an allocation to its funding donation.

7. **Missing owner FK on `Documents`.** `Documents` has no polymorphic owner. → add
   `owner_type` + `owner_id` (entity + id) so a document attaches to any record (mirrors
   ERPNext's Dynamic Link / attachment model).

8. **Reference-table PKs must be real, stable keys.** Several lookup rows have blank `id`
   (Banks 5–10, deposit/document/spons types). → assign sequential integer PKs on rebuild.

9. **`Audit` should not be hand-maintained.** ERPNext tracks document history natively
   (Version DocType + timeline). → keep a light `audit_log` for the spreadsheet/Tkinter era,
   but **do not migrate** it; ERPNext supersedes it.

---

## 4. Target canonical schema (3NF)

Snake_case, singular concept / plural table, integer surrogate PKs, one direction per FK.
`◆` = master/lookup, `▲` = core entity, `↔` = link/child table.

```
◆ cities(id, name)
◆ schools(id, name, city_id→cities)
◆ banks(id, name)
◆ bank_branches(id, name, location, bank_id→banks)
◆ deposit_types(id, name, is_recurring)          -- ERPNext: Mode of Payment
◆ document_types(id, name)
◆ sponsorship_types(id, name)                    -- yearly/monthly/1-time
◆ eligibility_criteria(id, max_children, max_net_income, min_amount, max_amount)

▲ persons(id, first_name, middle_name, last_name, gender, birth_date,
          national_id, city_id→cities, created_at, updated_at)
↔ contacts(id, person_id→persons, primary_phone, phone2, whatsapp, email, address)
↔ bank_accounts(id, person_id→persons, bank_branch_id→bank_branches, number, iban)

▲ families(id, family_code, status, notes, created_at, updated_at)
↔ representatives(id, person_id→persons, family_id→families, role)   -- father/mother/guardian
↔ family_members(id, family_id→families, person_id→persons, notes)

▲ orphans(id, person_id→persons, family_id→families, school_id→schools,
          health_status, is_adult, is_active, assigned_volunteer_id→volunteers,
          created_at, updated_at)

▲ donors(id, person_id→persons, donor_code, donor_type, status, join_date)
▲ volunteers(id, person_id→persons, volunteer_code, specialization, status, join_date)
↔ volunteer_activities(id, volunteer_id→volunteers, activity_type, description,
                       activity_date, hours_spent)
▲ employees(id, person_id→persons, role, notes)
▲ system_users(id, person_id→persons, username, password_hash, role, is_active, last_login)

▲ sponsorships(id, orphan_id→orphans, donor_id→donors, volunteer_id→volunteers,
              sponsorship_type_id→sponsorship_types, status, start_date, end_date, amount)

▲ donations(id, donor_id→donors, amount, currency, date, deposit_type_id→deposit_types,
           reference, notes)                                          -- money IN
▲ disbursements(id, sponsorship_id→sponsorships, orphan_id→orphans, donation_id→donations,
               amount, payment_date, method, reference_number, status) -- money OUT

▲ assessments(id, family_id→families, rep_id→representatives, date,
             salary, side_income, gov_support_daman, gov_support_tadamun, gov_support_child,
             rent, utilities, food, education, health, other_expenses,
             is_accepted, notes)                    -- total_income/net_income = COMPUTED
↔ documents(id, document_type_id→document_types, owner_type, owner_id,
           path, issue_date, expiry_date, reference, notes)
   audit_log(id, table_name, record_id, action, reason, by_user, at)  -- not migrated
```

**Computed (never stored) values:** `assessments.total_income = salary + side_income +
gov_support_daman + gov_support_tadamun + gov_support_child`; `total_expenses = rent + utilities
+ food + education + health + other_expenses`; `net_income = total_income − total_expenses`;
`families.number_of_children = count(orphans where family_id = …)`;
`donors.total_donated = sum(donations)`.

### 4.1 ERD (relationships)

```mermaid
erDiagram
  PERSONS ||--o| CONTACTS : has
  PERSONS ||--o{ BANK_ACCOUNTS : owns
  PERSONS ||--o| ORPHANS : "is-a"
  PERSONS ||--o| DONORS : "is-a"
  PERSONS ||--o| VOLUNTEERS : "is-a"
  PERSONS ||--o| EMPLOYEES : "is-a"
  PERSONS ||--o| SYSTEM_USERS : "is-a"
  CITIES ||--o{ PERSONS : from
  CITIES ||--o{ SCHOOLS : in
  FAMILIES ||--o{ REPRESENTATIVES : has
  FAMILIES ||--o{ FAMILY_MEMBERS : has
  FAMILIES ||--o{ ORPHANS : includes
  FAMILIES ||--o{ ASSESSMENTS : assessed_by
  SCHOOLS ||--o{ ORPHANS : enrolls
  ORPHANS ||--o{ SPONSORSHIPS : sponsored_by
  DONORS ||--o{ SPONSORSHIPS : funds
  DONORS ||--o{ DONATIONS : gives
  VOLUNTEERS ||--o{ SPONSORSHIPS : manages
  VOLUNTEERS ||--o{ VOLUNTEER_ACTIVITIES : logs
  SPONSORSHIPS ||--o{ DISBURSEMENTS : pays
  DONATIONS ||--o{ DISBURSEMENTS : funds
  BANKS ||--o{ BANK_BRANCHES : has
  BANK_BRANCHES ||--o{ BANK_ACCOUNTS : holds
```

---

## 5. ERPNext / Frappe Non-Profit mapping

> **Important platform fact (verified against source):** the Non-Profit module was **removed
> from core ERPNext in v14** (`erpnext/patches/v14_0/delete_non_profit_doctypes.py`) and now
> ships as a **standalone Frappe app** (`frappe/non_profit`). Plan the migration against that
> app plus core Frappe/ERPNext DocTypes, **on ERPNext v14+ / v15**.

Stock Non-Profit DocTypes available: **Donor, Donor Type, Donation, Member, Membership,
Membership Type, Chapter, Chapter Member, Volunteer, Volunteer Type, Volunteer Skill, Grant
Application, Tax Exemption 80G Certificate, Non Profit Settings.**

### 5.1 Entity → DocType mapping

| Canonical table | ERPNext target | Kind | Notes |
|---|---|---|---|
| persons | **Contact** (+ Address) | core | ERPNext has no single "Person" master; identity lives on each role doc + a shared Contact/Address linked via Dynamic Link. Keep `persons` normalized in our schema; on import, create one Contact (+Address) and link. |
| contacts | **Contact** + **Address** | core | primary_phone/phone2/whatsapp → Contact phone rows; address → Address. |
| cities | **Territory** | core | Or Address.city. |
| schools | **custom: School** | custom | Link target for orphan education. |
| banks | **Bank** | core | |
| bank_branches | **Bank** (branch/BIC) / **custom** | core | |
| bank_accounts | **Bank Account** | core | party_type/party = Contact/Donor. |
| deposit_types | **Mode of Payment** | core | cash / bank transfer. |
| donors | **Donor** (+ Donor Type) | stock NP | donor_code → naming series. |
| donations | **Donation** | stock NP | amount, date, mode_of_payment, paid, donor. |
| volunteers | **Volunteer** (+ Volunteer Type/Skill) | stock NP | specialization → Volunteer Skill. |
| volunteer_activities | **custom child / ToDo / Event** | custom | Activity log. |
| employees | **Employee** (HR) or Volunteer | core | NPO staff. |
| system_users | **User** | core Frappe | role → Role Profile / permissions. |
| families | **custom: Family (Household)** | custom | family_code → naming series. |
| representatives | **custom child: Family Guardian** on Family | custom | role = father/mother/guardian; links Contact. |
| family_members | **custom child: Family Member** on Family | custom | |
| orphans | **custom: Beneficiary** (a.k.a. Orphan) | custom | The central NGO DocType. Links Contact, Family, School, assigned Volunteer. |
| sponsorships | **custom: Sponsorship** | custom | Links Beneficiary ↔ Donor (+ Volunteer), type, dates, amount. |
| disbursements | **Payment Entry** or **custom: Disbursement** | core/custom | Outflow to beneficiary; ties to Donation + Sponsorship. |
| assessments | **custom: Family Assessment** | custom | Means test; income/expense fields; is_accepted. |
| eligibility_criteria | **custom: Eligibility Criteria** or Non Profit Settings | custom | Bands used to auto-decide `is_accepted`. |
| documents | **File attachments** / **custom: Beneficiary Document** | core/custom | Use custom DocType when issue/expiry tracking matters; else native attachment. |
| document_types | **Select** or **custom: Document Type** | custom | |
| sponsorship_types | **Select** on Sponsorship | — | yearly/monthly/1-time. |
| audit_log | **Version** + timeline | core | Native; do **not** migrate. |

### 5.2 Field-level mapping — key custom DocTypes

**Beneficiary (Orphan)** ← `orphans` + `persons`
`beneficiary_name` (person full name) · `naming_series` ORPHAN-.YYYY.- · `contact`→Contact ·
`family`→Family · `school`→School · `date_of_birth` · `gender` · `national_id` ·
`health_status` · `is_adult` (Check) · `is_active` (Check) · `assigned_volunteer`→Volunteer.

**Family (Household)** ← `families`
`naming_series` FAM-.YYYY.- · `status` (Select active/inactive/completed) · `number_of_children`
(read-only, computed) · `guardians` (child table Family Guardian) · `members` (child table) ·
`notes`.

**Sponsorship** ← `sponsorships`
`beneficiary`→Beneficiary · `donor`→Donor · `volunteer`→Volunteer · `sponsorship_type`
(Select) · `status` (Select active/paused/completed) · `start_date` · `end_date` ·
`amount` (Currency).

**Family Assessment** ← `assessments`
`family`→Family · `assessment_date` · income group (salary, side_income, gov_support_daman,
gov_support_tadamun, gov_support_child) · expense group (rent, utilities, food, education,
health, other_expenses) · `total_income`/`total_expenses`/`net_income` (read-only, computed
via a `on_validate` hook) · `is_accepted` (Check, auto-set from Eligibility Criteria) · `notes`.

### 5.3 ERPNext conventions to adopt **now** (so migration is mechanical)

- **Naming series** instead of bare integer ids for master entities:
  `ORPHAN-.YYYY.-`, `FAM-.YYYY.-`, `DONOR-.YYYY.-`, `VOL-.YYYY.-`. Keep the integer `id`
  as a stable `legacy_id` column for the import cross-walk.
- **Separate Contact/Address** from role records (already true in our schema).
- **Child tables** for owned one-to-many (`representatives`, `family_members`,
  `volunteer_activities`, assessment lines) — model them so they map to Frappe child DocTypes.
- **Links reference `name`, not integer id** — so keep a `legacy_id → name` map per table at
  import time; a `python-frappe` import script (Data Import or API) consumes the exported JSON.
- **Currency** stored per money row (`donations.currency`) — align to a single Company currency
  or enable multi-currency in ERPNext.
- Keep the existing `exports/*.json` pipeline — it becomes the **import feed** for ERPNext
  (Frappe `Data Import` accepts CSV/JSON; `relationships.json` documents the FK graph).

---

## 6. Forms architecture (ODS macros + Excel + Tkinter)

Goal: a person can **input** and **view** records from three front-ends without diverging.
The anti-drift principle is a **single form definition** consumed by all three.

### 6.1 Single source of form definitions

Add `exports/forms_spec.json` (hand-authored or generated), one entry per form:

```json
{
  "orphan": {
    "table": "orphans",
    "title_en": "Register Orphan", "title_ar": "تسجيل يتيم",
    "fields": [
      {"name": "person_id", "label_en": "Person", "type": "link", "target": "persons", "required": true},
      {"name": "family_id", "label_en": "Family", "type": "link", "target": "families"},
      {"name": "school_id", "label_en": "School", "type": "link", "target": "schools"},
      {"name": "health_status", "label_en": "Health", "type": "select", "options": ["Good","Fair","Special needs"]},
      {"name": "is_adult", "type": "bool"}, {"name": "is_active", "type": "bool"}
    ]
  }
}
```

All three front-ends read this spec, so labels, field order, required flags, dropdown sources
and validation stay identical everywhere — and it doubles as documentation for the ERPNext
form (`.json` DocType) later.

### 6.2 Per-platform delivery

**A. LibreOffice ODS (APSO Python macros)** — matches current repo design.
- `input_dashboards` sheet hosts one button per form; each button calls a macro in
  `kahatayn_macros.py` that reads the spec, opens an input dialog (or an in-sheet form block),
  validates, and appends a row to the target sheet.
- **View**: parameterized "view" sheets (`view_*`) driven by macros that filter a table and
  render read-only results; drop-downs use Data Validation sourced from lookup sheets.
- Requires the **APSO** extension (already documented). *Note: macros can be authored here but
  must be run inside LibreOffice on your machine — they can't be executed in this sandbox.*

**B. Excel (`.xlsx`, openpyxl)** — for staff who use Excel.
- Native **Data Validation** dropdowns bound to named ranges over the lookup sheets (no macros
  needed for input); **structured Tables** per entity; **VLOOKUP/XLOOKUP** to show linked names.
- Optional light VBA only if in-cell forms are wanted; default is validation + tables so the
  file stays macro-free and portable. `mini_db/repo/xsls.py` already reads/writes XLSX.

**C. Tkinter desktop app (`mini_db/ui`)** — the full CRUD app.
- Generate input/view forms from `forms_spec.json` so the app's forms match ODS/Excel exactly.
- Reuse existing `repo/` backends (SQLite/XLSX/ODS) and `service/` (auth, i18n EN/AR, PDF,
  backup). Add list/search/detail views bound to the same spec.

### 6.3 Consistency guarantee
`convert.py` gains a `--check-forms` mode that verifies every field in `forms_spec.json` exists
in the target sheet's schema — run in CI/pre-commit so forms never reference dropped columns.

---

## 7. Phased implementation roadmap

| Phase | Deliverable | Depends on |
|---|---|---|
| **0. Sync** ✅ | Folder reconciled with origin; git clone; exports regenerated; `.gitattributes`. | done |
| **1. Schema refactor** | Rebuild `main.ods` to §4 canonical schema (rename tables/columns, drop redundant FKs & junk, add owner FK to documents, add `legacy_id`). Update `convert.py` `FK_ALIASES` (`sponsorship` typo fix) & relationship detection. Update SQLAlchemy models to match. | plan approval |
| **2. Lookups & reference data** | Assign stable PKs to all lookup rows; seed deposit/document/sponsorship types, banks, cities, criteria. | 1 |
| **3. Form spec** | Author `exports/forms_spec.json` for all input & view forms (EN/AR). | 1 |
| **4. Forms — ODS** | APSO macros for input + view sheets driven by the spec. | 3 |
| **5. Forms — Excel** | Validation-driven `.xlsx` workbook (named ranges, tables, lookups). | 3 |
| **6. Forms — Tkinter** | Spec-driven CRUD/search/detail in `mini_db/ui`. | 3 |
| **7. Computed & integrity** | Formula/derived fields; `--check-forms` validator; referential-integrity checks in `convert.py`. | 1–6 |
| **8. ERPNext dry-run** | Build custom DocTypes (Beneficiary, Family, Sponsorship, Family Assessment, School, Eligibility Criteria) on a Frappe test bench; write a Data-Import/API script that consumes `exports/*.json`; validate a sample load with the `legacy_id → name` cross-walk. | 1–7 (you lead) |

Phases 1–7 are the "finish this up" work. Phase 8 is your ERPNext customization, prepared for
by everything above.

---

## 8. Open decisions for you

1. **Disbursements**: model money-out as ERPNext **Payment Entry** (full accounting) or a
   lightweight custom **Disbursement** DocType (simpler, no ledger)?
2. **Person identity in ERPNext**: accept ERPNext's role-centric model (name duplicated on
   Donor/Volunteer/Beneficiary + shared Contact/Address), or introduce a custom **Person**
   master DocType that all roles link to (cleaner, more work)?
3. **Multi-currency**: are donations only in one currency, or must we enable ERPNext
   multi-currency?
4. **Documents**: native File attachments (simplest) or a custom **Beneficiary Document**
   DocType (needed if you must report on ID/certificate expiry)?
5. **Target ERPNext version**: v15 (recommended) or v14?

Answering these lets Phase 1 lock the exact column set before the `main.ods` rebuild.
