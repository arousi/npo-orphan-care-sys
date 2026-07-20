"""Import the convert.py exports (exports/data/*.json) into npo_care doctypes.

Usage:
    bench --site <site> execute npo_care.import_legacy.run \\
        --kwargs "{'path': '/path/to/npo-orphan-care-sys/exports/data'}"

Idempotent: rows whose legacy_id already exists in the target doctype are
skipped, so the script can be re-run after fixing bad source rows.

Not migrated (by design — see FRAPPE_MIGRATION_GUIDE.md):
    employees / system_users  -> create Frappe Users + roles by hand
    audit_log                 -> stays in the ODS archive; Frappe Versions
                                 take over from day one
    banks / bank_branches     -> flattened into NPO Bank Account data fields
"""
import json
import os

import frappe
from frappe.utils import cint, flt

SPONSORSHIP_TYPE_MAP = {"yearly": "Yearly", "monthly": "Monthly",
                        "1-time": "One-time"}
PAYMENT_METHOD_MAP = {"cash": "Cash", "bank transfer": "Bank Transfer",
                      "cheque": "Cheque"}


def _load(path, table):
    fp = os.path.join(path, f"{table}.json")
    if not os.path.exists(fp):
        print(f"-- {table}: no export file, skipped")
        return []
    with open(fp, encoding="utf-8") as f:
        payload = json.load(f)
    return payload["records"] if isinstance(payload, dict) else payload


def _insert(doctype, fields, legacy_id):
    """Insert unless this legacy row was already imported. Returns docname."""
    existing = frappe.db.get_value(doctype, {"legacy_id": str(legacy_id)})
    if existing:
        return existing
    doc = frappe.get_doc({"doctype": doctype, "legacy_id": str(legacy_id),
                          **{k: v for k, v in fields.items()
                             if v not in (None, "")}})
    doc.insert(ignore_permissions=True)
    return doc.name


def _full_name(person):
    return " ".join(p for p in [person.get("first_name"),
                                person.get("middle_name"),
                                person.get("last_name")] if p)


def run(path="exports/data"):
    stats = {}

    persons = {str(r["id"]): r for r in _load(path, "persons")}
    contacts_src = {str(r["person_id"]): r for r in _load(path, "contacts")}
    cities = {str(r["id"]): r["name"] for r in _load(path, "cities")}

    # -- lookups -------------------------------------------------------
    for name in cities.values():
        if not frappe.db.exists("City", name):
            frappe.get_doc({"doctype": "City", "city_name": name}).insert(
                ignore_permissions=True)

    schools = {}
    for r in _load(path, "schools"):
        schools[str(r["id"])] = _insert("School", {
            "school_name": r["name"],
            "city": cities.get(str(r.get("city_id"))),
        }, r["id"])
    stats["School"] = len(schools)

    # -- persons -> Contact -------------------------------------------
    contact_of = {}   # person legacy id -> Contact name
    for pid, p in persons.items():
        existing = frappe.db.get_value("Contact", {"legacy_id": pid})
        if existing:
            contact_of[pid] = existing
            continue
        c = contacts_src.get(pid, {})
        doc = frappe.get_doc({
            "doctype": "Contact",
            "legacy_id": pid,
            "first_name": p.get("first_name") or "?",
            "middle_name": p.get("middle_name"),
            "last_name": p.get("last_name"),
            "gender": (p.get("gender") or "").title() or None,
            "national_id": p.get("national_id"),
            "whatsapp": c.get("whatsapp"),
        })
        if c.get("primary_phone"):
            doc.append("phone_nos", {"phone": c["primary_phone"],
                                     "is_primary_mobile_no": 1})
        if c.get("phone2"):
            doc.append("phone_nos", {"phone": c["phone2"]})
        if c.get("email"):
            doc.append("email_ids", {"email_id": c["email"],
                                     "is_primary": 1})
        doc.insert(ignore_permissions=True)
        contact_of[pid] = doc.name
    stats["Contact"] = len(contact_of)

    # -- families (+ guardians / members child rows) -------------------
    guardians_by_family = {}
    for r in _load(path, "representatives"):
        guardians_by_family.setdefault(str(r["family_id"]), []).append(r)
    members_by_family = {}
    for r in _load(path, "family_members"):
        members_by_family.setdefault(str(r["family_id"]), []).append(r)

    families = {}
    for r in _load(path, "families"):
        fid = str(r["id"])
        existing = frappe.db.get_value("Family", {"legacy_id": fid})
        if existing:
            families[fid] = existing
            continue
        doc = frappe.get_doc({
            "doctype": "Family",
            "legacy_id": fid,
            "status": (r.get("status") or "active").title(),
            "notes": r.get("notes"),
        })
        for g in guardians_by_family.get(fid, []):
            contact = contact_of.get(str(g.get("person_id")))
            if contact:
                doc.append("guardians", {
                    "contact": contact,
                    "role": (g.get("role") or "Guardian").title(),
                })
        for m in members_by_family.get(fid, []):
            contact = contact_of.get(str(m.get("person_id")))
            if contact:
                doc.append("members", {"contact": contact,
                                       "notes": m.get("notes")})
        doc.insert(ignore_permissions=True)
        families[fid] = doc.name
    stats["Family"] = len(families)

    # -- volunteers / donors ------------------------------------------
    volunteers = {}
    for r in _load(path, "volunteers"):
        p = persons.get(str(r.get("person_id")), {})
        volunteers[str(r["id"])] = _insert("Volunteer", {
            "volunteer_name": _full_name(p) or r.get("volunteer_code"),
            "contact": contact_of.get(str(r.get("person_id"))),
            "specialization": r.get("specialization"),
            "status": (r.get("status") or "active").title(),
            "join_date": r.get("join_date"),
        }, r["id"])
    stats["Volunteer"] = len(volunteers)

    donors = {}
    for r in _load(path, "donors"):
        p = persons.get(str(r.get("person_id")), {})
        donors[str(r["id"])] = _insert("Donor", {
            "donor_name": _full_name(p) or r.get("donor_code"),
            "contact": contact_of.get(str(r.get("person_id"))),
            "donor_type": (r.get("donor_type") or "Individual").title(),
            "status": (r.get("status") or "active").title(),
            "join_date": r.get("join_date"),
        }, r["id"])
    stats["Donor"] = len(donors)

    # -- orphans -> Beneficiary ---------------------------------------
    beneficiaries = {}
    for r in _load(path, "orphans"):
        p = persons.get(str(r.get("person_id")), {})
        beneficiaries[str(r["id"])] = _insert("Beneficiary", {
            "beneficiary_name": _full_name(p) or f"Orphan {r['id']}",
            "gender": (p.get("gender") or "").title() or None,
            "date_of_birth": p.get("birth_date"),
            "national_id": p.get("national_id"),
            "contact": contact_of.get(str(r.get("person_id"))),
            "family": families.get(str(r.get("family_id"))),
            "school": schools.get(str(r.get("school_id"))),
            "health_status": r.get("health_status"),
            "is_adult": cint(r.get("is_adult")),
            "is_active": cint(r.get("is_active", 1)),
            "assigned_volunteer": volunteers.get(
                str(r.get("assigned_volunteer_id"))),
        }, r["id"])
    stats["Beneficiary"] = len(beneficiaries)

    # -- bank accounts -------------------------------------------------
    branches = {str(r["id"]): r for r in _load(path, "bank_branches")}
    banks = {str(r["id"]): r["name"] for r in _load(path, "banks")}
    n = 0
    for r in _load(path, "bank_accounts"):
        contact = contact_of.get(str(r.get("person_id")))
        if not contact:
            continue
        branch = branches.get(str(r.get("bank_branch_id")), {})
        _insert("NPO Bank Account", {
            "contact": contact,
            "bank_name": banks.get(str(branch.get("bank_id"))),
            "branch": branch.get("name"),
            "account_number": r.get("number"),
            "iban": r.get("iban"),
        }, r["id"])
        n += 1
    stats["NPO Bank Account"] = n

    # -- transactions --------------------------------------------------
    spons_types = {str(r["id"]): SPONSORSHIP_TYPE_MAP.get(
        (r["name"] or "").lower(), "Monthly")
        for r in _load(path, "sponsorship_types")}
    sponsorships = {}
    for r in _load(path, "sponsorships"):
        sponsorships[str(r["id"])] = _insert("Sponsorship", {
            "beneficiary": beneficiaries.get(str(r.get("orphan_id"))),
            "donor": donors.get(str(r.get("donor_id"))),
            "volunteer": volunteers.get(str(r.get("volunteer_id"))),
            "sponsorship_type": spons_types.get(
                str(r.get("sponsorship_type_id")), "Monthly"),
            "status": (r.get("status") or "active").title(),
            "start_date": r.get("start_date"),
            "end_date": r.get("end_date"),
            "amount": flt(r.get("amount")),
            "currency": r.get("currency") or "LYD",
        }, r["id"])
    stats["Sponsorship"] = len(sponsorships)

    deposit_types = {str(r["id"]): PAYMENT_METHOD_MAP.get(
        (r["name"] or "").lower(), "Bank Transfer")
        for r in _load(path, "deposit_types")}
    donations = {}
    for r in _load(path, "donations"):
        donations[str(r["id"])] = _insert("Donation", {
            "donor": donors.get(str(r.get("donor_id"))),
            "date": r.get("date"),
            "amount": flt(r.get("amount")),
            "currency": r.get("currency") or "LYD",
            "payment_method": deposit_types.get(str(r.get("deposit_type_id"))),
            "reference": r.get("reference"),
            "notes": r.get("notes"),
        }, r["id"])
    stats["Donation"] = len(donations)

    n = 0
    for r in _load(path, "disbursements"):
        _insert("Disbursement", {
            "sponsorship": sponsorships.get(str(r.get("sponsorship_id"))),
            "beneficiary": beneficiaries.get(str(r.get("orphan_id"))),
            "donation": donations.get(str(r.get("donation_id"))),
            "amount": flt(r.get("amount")),
            "currency": r.get("currency") or "LYD",
            "payment_date": r.get("payment_date"),
            "method": PAYMENT_METHOD_MAP.get(
                (r.get("method") or "").lower()),
            "reference_number": r.get("reference_number"),
            "status": (r.get("status") or "Paid").title(),
        }, r["id"])
        n += 1
    stats["Disbursement"] = n

    n = 0
    for r in _load(path, "volunteer_activities"):
        _insert("Volunteer Activity", {
            "volunteer": volunteers.get(str(r.get("volunteer_id"))),
            "activity_type": r.get("activity_type"),
            "description": r.get("description"),
            "activity_date": r.get("activity_date"),
            "hours_spent": flt(r.get("hours_spent")),
        }, r["id"])
        n += 1
    stats["Volunteer Activity"] = n

    n = 0
    for r in _load(path, "assessments"):
        _insert("Family Assessment", {
            "family": families.get(str(r.get("family_id"))),
            "assessment_date": r.get("date"),
            **{f: flt(r.get(f)) for f in
               ["salary", "side_income", "gov_support_daman",
                "gov_support_tadamun", "gov_support_child", "rent",
                "utilities", "food", "education", "health",
                "other_expenses"]},
            "is_accepted": cint(r.get("is_accepted")),
            "notes": r.get("notes"),
        }, r["id"])
        n += 1
    stats["Family Assessment"] = n

    # -- documents (orphan-owned only; other owner types logged) -------
    doc_types = {str(r["id"]): r["name"]
                 for r in _load(path, "document_types")}
    n = skipped = 0
    for r in _load(path, "documents"):
        if (r.get("owner_type") or "").lower() not in ("orphans", "orphan"):
            skipped += 1
            continue
        beneficiary = beneficiaries.get(str(r.get("owner_id")))
        if not beneficiary:
            skipped += 1
            continue
        _insert("Beneficiary Document", {
            "beneficiary": beneficiary,
            "document_type": doc_types.get(str(r.get("document_type_id")),
                                           "Other"),
            "issue_date": r.get("issue_date"),
            "expiry_date": r.get("expiry_date"),
            "reference": r.get("reference"),
            # ponytail: file itself not uploaded; legacy path kept for a
            # later bulk-attach pass over the documents/ directory
            "notes": f"legacy file: {r.get('path')}" if r.get("path") else None,
        }, r["id"])
        n += 1
    stats["Beneficiary Document"] = f"{n} (+{skipped} non-orphan rows skipped)"

    # -- eligibility criteria (Single) --------------------------------
    rows = _load(path, "eligibility_criteria")
    if rows:
        c = rows[0]
        criteria = frappe.get_single("Eligibility Criteria")
        criteria.max_children = cint(c.get("max_children"))
        criteria.max_net_income = flt(c.get("max_net_income"))
        criteria.min_amount = flt(c.get("min_amount"))
        criteria.max_amount = flt(c.get("max_amount"))
        criteria.save(ignore_permissions=True)
        stats["Eligibility Criteria"] = "set"

    frappe.db.commit()
    print("\nImport summary")
    for doctype, count in stats.items():
        print(f"  {doctype}: {count}")
    print("\nReconcile these counts against exports/data/*.json before cutover.")
