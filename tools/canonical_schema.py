"""
Canonical (3NF) schema for the NPO Orphan Care System.

Single source of truth used to (re)build main.ods, generate forms_spec.json,
and keep the SQLAlchemy models aligned. See NORMALIZATION_ERPNEXT_PLAN.md §4.

Conventions
-----------
* snake_case table and column names, no spaces.
* integer surrogate PK `id` (also serves as the legacy cross-walk key for ERPNext import).
* one direction per foreign key (`<name>_id`).
* computed values (assessment totals, family child counts, donor totals) are NOT stored.
* money rows carry an explicit `currency` (multi-currency enabled).
"""

from collections import OrderedDict

# ------------------------------------------------------------------ lookups
LOOKUP_SHEETS = OrderedDict({
    "cities":             ["id", "name"],
    "schools":            ["id", "name", "city_id"],
    "banks":              ["id", "name"],
    "bank_branches":      ["id", "name", "location", "bank_id"],
    "deposit_types":      ["id", "name", "is_recurring"],
    "document_types":     ["id", "name"],
    "sponsorship_types":  ["id", "name"],
    "eligibility_criteria": ["id", "max_children", "max_net_income", "min_amount", "max_amount"],
})

# ------------------------------------------------------------------ entities
ENTITY_SHEETS = OrderedDict({
    "persons": ["id", "first_name", "middle_name", "last_name", "gender",
                "birth_date", "national_id", "city_id", "created_at", "updated_at"],
    "contacts": ["id", "person_id", "primary_phone", "phone2", "whatsapp", "email", "address"],
    "bank_accounts": ["id", "person_id", "bank_branch_id", "number", "iban"],

    "families": ["id", "family_code", "status", "notes", "created_at", "updated_at"],
    "representatives": ["id", "person_id", "family_id", "role"],
    "family_members": ["id", "family_id", "person_id", "notes"],

    "orphans": ["id", "person_id", "family_id", "school_id", "health_status",
                "is_adult", "is_active", "assigned_volunteer_id", "created_at", "updated_at"],

    "donors": ["id", "person_id", "donor_code", "donor_type", "status", "join_date"],
    "volunteers": ["id", "person_id", "volunteer_code", "specialization", "status", "join_date"],
    "volunteer_activities": ["id", "volunteer_id", "activity_type", "description",
                             "activity_date", "hours_spent"],
    "employees": ["id", "person_id", "role", "notes"],
    "system_users": ["id", "person_id", "username", "password_hash", "role",
                     "is_active", "last_login"],

    "sponsorships": ["id", "orphan_id", "donor_id", "volunteer_id", "sponsorship_type_id",
                     "status", "start_date", "end_date", "amount", "currency"],
    "donations": ["id", "donor_id", "amount", "currency", "date",
                  "deposit_type_id", "reference", "notes"],          # money IN
    "disbursements": ["id", "sponsorship_id", "orphan_id", "donation_id", "amount",
                      "currency", "payment_date", "method", "reference_number", "status"],  # money OUT

    "assessments": ["id", "family_id", "rep_id", "date",
                    "salary", "side_income", "gov_support_daman", "gov_support_tadamun",
                    "gov_support_child", "rent", "utilities", "food", "education",
                    "health", "other_expenses", "is_accepted", "notes"],
    # NOTE: total_income / total_expenses / net_income are COMPUTED, not stored.

    "documents": ["id", "document_type_id", "owner_type", "owner_id", "path",
                  "issue_date", "expiry_date", "reference", "notes"],
    "audit_log": ["id", "table_name", "record_id", "action", "reason", "by_user", "at"],
})

# ------------------------------------------------------------------ FK graph
# column -> (target_table, target_column)
FOREIGN_KEYS = {
    "schools.city_id": ("cities", "id"),
    "bank_branches.bank_id": ("banks", "id"),
    "contacts.person_id": ("persons", "id"),
    "bank_accounts.person_id": ("persons", "id"),
    "bank_accounts.bank_branch_id": ("bank_branches", "id"),
    "persons.city_id": ("cities", "id"),
    "representatives.person_id": ("persons", "id"),
    "representatives.family_id": ("families", "id"),
    "family_members.family_id": ("families", "id"),
    "family_members.person_id": ("persons", "id"),
    "orphans.person_id": ("persons", "id"),
    "orphans.family_id": ("families", "id"),
    "orphans.school_id": ("schools", "id"),
    "orphans.assigned_volunteer_id": ("volunteers", "id"),
    "donors.person_id": ("persons", "id"),
    "volunteers.person_id": ("persons", "id"),
    "volunteer_activities.volunteer_id": ("volunteers", "id"),
    "employees.person_id": ("persons", "id"),
    "system_users.person_id": ("persons", "id"),
    "sponsorships.orphan_id": ("orphans", "id"),
    "sponsorships.donor_id": ("donors", "id"),
    "sponsorships.volunteer_id": ("volunteers", "id"),
    "sponsorships.sponsorship_type_id": ("sponsorship_types", "id"),
    "donations.donor_id": ("donors", "id"),
    "donations.deposit_type_id": ("deposit_types", "id"),
    "disbursements.sponsorship_id": ("sponsorships", "id"),
    "disbursements.orphan_id": ("orphans", "id"),
    "disbursements.donation_id": ("donations", "id"),
    "assessments.family_id": ("families", "id"),
    "assessments.rep_id": ("representatives", "id"),
}

# ------------------------------------------------------------------ seed data
LOOKUP_SEED = {
    "cities": [
        [1, "Tripoli"], [2, "Zawia"], [3, "Misurata"],
        [4, "Zintan"], [5, "Tarhuna"], [6, "Tajura"],
    ],
    "banks": [
        [1, "Jumhurya"], [2, "Islamic"], [3, "Nuran"], [4, "NCB"],
    ],
    "deposit_types": [
        [1, "cash", 0], [2, "bank transfer", 0],
    ],
    "document_types": [
        [1, "National ID"], [2, "Passport"], [3, "Medical Report"],
        [4, "Death Certificate"], [5, "Birth Certificate"],
    ],
    "sponsorship_types": [
        [1, "yearly"], [2, "monthly"], [3, "1-time"],
    ],
}

# computed (documentation only; never stored)
COMPUTED = {
    "assessments.total_income": "salary + side_income + gov_support_daman + gov_support_tadamun + gov_support_child",
    "assessments.total_expenses": "rent + utilities + food + education + health + other_expenses",
    "assessments.net_income": "total_income - total_expenses",
    "families.number_of_children": "count(orphans where family_id = families.id)",
    "donors.total_donated": "sum(donations.amount where donor_id = donors.id)",
}

ALL_SHEETS = OrderedDict(list(LOOKUP_SHEETS.items()) + list(ENTITY_SHEETS.items()))
