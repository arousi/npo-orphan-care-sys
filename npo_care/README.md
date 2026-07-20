# NPO Care (`npo_care`)

Frappe app for orphan & family care management — the successor of the
Kahatayn `main.ods` workbook and the `mini_db` Tkinter app.
Depends on **frappe only** (no ERPNext).

Doctypes: Family (+ Guardian/Member child tables), Beneficiary, School, City,
Donor, Volunteer, Volunteer Activity, Sponsorship, Donation, Disbursement,
Family Assessment, Beneficiary Document, NPO Bank Account,
Eligibility Criteria (Single).

## Install

```bash
bench get-app /path/to/npo-orphan-care-sys/npo_care
bench --site <site> install-app npo_care
bench --site <site> migrate
```

## Import legacy data

```bash
# in the workbook repo first:
python convert.py && python tools/validate_data.py

bench --site <site> execute npo_care.import_legacy.run \
    --kwargs "{'path': '/path/to/npo-orphan-care-sys/exports/data'}"
```

See `../FRAPPE_MIGRATION_GUIDE.md` in the parent repo for the full
migration runbook and the ODS → Frappe mapping.
