"""
Generate exports/forms_spec.json — the single source of truth for data-entry &
view forms consumed by all three front-ends (LibreOffice ODS/APSO macros, Excel,
Tkinter). Bilingual (EN/AR) labels are harvested from the original dashboard sheets
and mapped onto the canonical schema (see NORMALIZATION_ERPNEXT_PLAN.md §4 & §6).

Field types: text, number, currency, date, bool, select, link, longtext.
`link` fields carry `target` (a lookup/entity table); the front-end sources the
dropdown from that table's id/name.

Run:  python tools/build_forms_spec.py
"""
import json
from pathlib import Path

FORMS = {
    "person": {
        "table": "persons",
        "title_en": "Register Person", "title_ar": "تسجيل شخص",
        "fields": [
            {"name": "first_name",  "label_en": "First Name",  "label_ar": "الإسم الأول", "type": "text", "required": True},
            {"name": "middle_name", "label_en": "Middle Name", "label_ar": "الإسم الثاني", "type": "text"},
            {"name": "last_name",   "label_en": "Last Name",   "label_ar": "اللقب", "type": "text", "required": True},
            {"name": "gender",      "label_en": "Gender",      "label_ar": "الجنس", "type": "select", "options": ["M", "F"]},
            {"name": "birth_date",  "label_en": "Birth Date",  "label_ar": "تاريخ الميلاد", "type": "date"},
            {"name": "national_id", "label_en": "National ID", "label_ar": "الرقم الوطني", "type": "text"},
            {"name": "city_id",     "label_en": "City",        "label_ar": "المدينة", "type": "link", "target": "cities"},
        ],
    },
    "contact": {
        "table": "contacts",
        "title_en": "Contact Info", "title_ar": "بيانات الاتصال",
        "fields": [
            {"name": "person_id",     "label_en": "Person",        "label_ar": "الشخص", "type": "link", "target": "persons", "required": True},
            {"name": "primary_phone", "label_en": "Primary Phone", "label_ar": "الهاتف الأساسي", "type": "text"},
            {"name": "phone2",        "label_en": "Phone 2",       "label_ar": "هاتف آخر", "type": "text"},
            {"name": "whatsapp",      "label_en": "WhatsApp",      "label_ar": "واتساب", "type": "text"},
            {"name": "email",         "label_en": "Email",         "label_ar": "البريد الإلكتروني", "type": "text"},
            {"name": "address",       "label_en": "Address",       "label_ar": "العنوان", "type": "text"},
        ],
    },
    "bank_account": {
        "table": "bank_accounts",
        "title_en": "Bank Account", "title_ar": "الحساب المصرفي",
        "fields": [
            {"name": "person_id",      "label_en": "Person",  "label_ar": "الشخص", "type": "link", "target": "persons", "required": True},
            {"name": "bank_branch_id", "label_en": "Branch",  "label_ar": "الفرع", "type": "link", "target": "bank_branches"},
            {"name": "number",         "label_en": "Account Number", "label_ar": "رقم الحساب", "type": "text"},
            {"name": "iban",           "label_en": "IBAN",    "label_ar": "أيبان", "type": "text"},
        ],
    },
    "family": {
        "table": "families",
        "title_en": "Register Family", "title_ar": "تسجيل أسرة",
        "fields": [
            {"name": "family_code", "label_en": "Family Code", "label_ar": "رمز الأسرة", "type": "text", "required": True},
            {"name": "status",      "label_en": "Status",      "label_ar": "الحالة", "type": "select", "options": ["active", "inactive", "completed"]},
            {"name": "notes",       "label_en": "Notes",       "label_ar": "ملاحظات", "type": "longtext"},
        ],
    },
    "representative": {
        "table": "representatives",
        "title_en": "Family Representative", "title_ar": "ممثل الأسرة",
        "fields": [
            {"name": "person_id", "label_en": "Person", "label_ar": "الشخص", "type": "link", "target": "persons", "required": True},
            {"name": "family_id", "label_en": "Family", "label_ar": "الأسرة", "type": "link", "target": "families", "required": True},
            {"name": "role",      "label_en": "Role",   "label_ar": "الصفة", "type": "select", "options": ["Father", "Mother", "Guardian", "Relative"]},
        ],
    },
    "orphan": {
        "table": "orphans",
        "title_en": "Register Orphan", "title_ar": "تسجيل يتيم",
        "fields": [
            {"name": "person_id",     "label_en": "Person",   "label_ar": "الشخص", "type": "link", "target": "persons", "required": True},
            {"name": "family_id",     "label_en": "Family",   "label_ar": "الأسرة", "type": "link", "target": "families"},
            {"name": "school_id",     "label_en": "School",   "label_ar": "المدرسة", "type": "link", "target": "schools"},
            {"name": "health_status", "label_en": "Health",   "label_ar": "الحالة الصحية", "type": "select", "options": ["Good", "Fair", "Special needs"]},
            {"name": "is_adult",      "label_en": "Is Adult", "label_ar": "بالغ", "type": "bool"},
            {"name": "is_active",     "label_en": "Active",   "label_ar": "نشِط", "type": "bool"},
            {"name": "assigned_volunteer_id", "label_en": "Assigned Volunteer", "label_ar": "المتطوع المسؤول", "type": "link", "target": "volunteers"},
        ],
    },
    "donor": {
        "table": "donors",
        "title_en": "Register Donor", "title_ar": "تسجيل متبرع",
        "fields": [
            {"name": "person_id",  "label_en": "Person",     "label_ar": "الشخص", "type": "link", "target": "persons"},
            {"name": "donor_code", "label_en": "Donor Code", "label_ar": "رمز المتبرع", "type": "text", "required": True},
            {"name": "donor_type", "label_en": "Donor Type", "label_ar": "نوع المتبرع", "type": "select", "options": ["Individual", "Organization"]},
            {"name": "status",     "label_en": "Status",     "label_ar": "الحالة", "type": "select", "options": ["active", "inactive"]},
            {"name": "join_date",  "label_en": "Join Date",  "label_ar": "تاريخ الانضمام", "type": "date"},
        ],
    },
    "volunteer": {
        "table": "volunteers",
        "title_en": "Register Volunteer", "title_ar": "تسجيل متطوع",
        "fields": [
            {"name": "person_id",      "label_en": "Person",         "label_ar": "الشخص", "type": "link", "target": "persons", "required": True},
            {"name": "volunteer_code", "label_en": "Volunteer Code", "label_ar": "رمز المتطوع", "type": "text", "required": True},
            {"name": "specialization", "label_en": "Specialization", "label_ar": "التخصص", "type": "text"},
            {"name": "status",         "label_en": "Status",         "label_ar": "الحالة", "type": "select", "options": ["active", "inactive", "terminated"]},
            {"name": "join_date",      "label_en": "Join Date",      "label_ar": "تاريخ الانضمام", "type": "date"},
        ],
    },
    "donation": {
        "table": "donations",
        "title_en": "Add Donation (Deposit)", "title_ar": "إضافة تبرع (إيداع)",
        "fields": [
            {"name": "donor_id",        "label_en": "Donor",       "label_ar": "المتبرع", "type": "link", "target": "donors", "required": True},
            {"name": "amount",          "label_en": "Amount",      "label_ar": "القيمة", "type": "currency", "required": True},
            {"name": "currency",        "label_en": "Currency",    "label_ar": "العملة", "type": "select", "options": ["LYD", "USD", "EUR"]},
            {"name": "date",            "label_en": "Date",        "label_ar": "تاريخ الإيداع", "type": "date"},
            {"name": "deposit_type_id", "label_en": "Deposit Type", "label_ar": "نوع الإيداع", "type": "link", "target": "deposit_types"},
            {"name": "reference",       "label_en": "Reference",   "label_ar": "الرقم المرجعي", "type": "text"},
            {"name": "notes",           "label_en": "Notes",       "label_ar": "ملاحظات", "type": "longtext"},
        ],
    },
    "sponsorship": {
        "table": "sponsorships",
        "title_en": "Add Sponsorship", "title_ar": "إضافة كفالة",
        "fields": [
            {"name": "orphan_id",           "label_en": "Orphan",      "label_ar": "اليتيم", "type": "link", "target": "orphans", "required": True},
            {"name": "donor_id",            "label_en": "Donor",       "label_ar": "المتبرع", "type": "link", "target": "donors"},
            {"name": "volunteer_id",        "label_en": "Volunteer",   "label_ar": "المتطوع", "type": "link", "target": "volunteers"},
            {"name": "sponsorship_type_id", "label_en": "Type",        "label_ar": "نوع الكفالة", "type": "link", "target": "sponsorship_types"},
            {"name": "status",              "label_en": "Status",      "label_ar": "الحالة", "type": "select", "options": ["active", "paused", "completed"]},
            {"name": "start_date",          "label_en": "Start Date",  "label_ar": "تاريخ البداية", "type": "date"},
            {"name": "end_date",            "label_en": "End Date",    "label_ar": "تاريخ النهاية", "type": "date"},
            {"name": "amount",              "label_en": "Amount",      "label_ar": "القيمة", "type": "currency"},
            {"name": "currency",            "label_en": "Currency",    "label_ar": "العملة", "type": "select", "options": ["LYD", "USD", "EUR"]},
        ],
    },
    "disbursement": {
        "table": "disbursements",
        "title_en": "Add Disbursement (Payment)", "title_ar": "إضافة صرف (دفعة)",
        "fields": [
            {"name": "sponsorship_id",   "label_en": "Sponsorship",  "label_ar": "الكفالة", "type": "link", "target": "sponsorships"},
            {"name": "orphan_id",        "label_en": "Orphan",       "label_ar": "اليتيم", "type": "link", "target": "orphans"},
            {"name": "donation_id",      "label_en": "Funding Donation", "label_ar": "التبرع الممول", "type": "link", "target": "donations"},
            {"name": "amount",           "label_en": "Amount",       "label_ar": "القيمة", "type": "currency", "required": True},
            {"name": "currency",         "label_en": "Currency",     "label_ar": "العملة", "type": "select", "options": ["LYD", "USD", "EUR"]},
            {"name": "payment_date",     "label_en": "Payment Date", "label_ar": "تاريخ الدفع", "type": "date"},
            {"name": "method",           "label_en": "Method",       "label_ar": "طريقة الدفع", "type": "text"},
            {"name": "reference_number", "label_en": "Reference No.", "label_ar": "الرقم المرجعي", "type": "text"},
            {"name": "status",           "label_en": "Status",       "label_ar": "الحالة", "type": "select", "options": ["completed", "pending", "failed"]},
        ],
    },
    "assessment": {
        "table": "assessments",
        "title_en": "Add Assessment", "title_ar": "إضافة تقييم لأسرة",
        "fields": [
            {"name": "family_id",           "label_en": "Family",          "label_ar": "الأسرة", "type": "link", "target": "families", "required": True},
            {"name": "rep_id",              "label_en": "Representative",  "label_ar": "الممثل", "type": "link", "target": "representatives"},
            {"name": "date",                "label_en": "Assessment Date", "label_ar": "تاريخ التقييم", "type": "date"},
            {"name": "salary",              "label_en": "Salary",          "label_ar": "المرتب", "type": "currency"},
            {"name": "side_income",         "label_en": "Side Income",     "label_ar": "الدخل الجانبي", "type": "currency"},
            {"name": "gov_support_daman",   "label_en": "Daman Support",   "label_ar": "مرتب الضمان", "type": "currency"},
            {"name": "gov_support_tadamun", "label_en": "Tadamun Support", "label_ar": "مرتب التضامن", "type": "currency"},
            {"name": "gov_support_child",   "label_en": "Child Support",   "label_ar": "مرتب الطفل", "type": "currency"},
            {"name": "rent",                "label_en": "Rent",            "label_ar": "الإيجار", "type": "currency"},
            {"name": "utilities",           "label_en": "Utilities",       "label_ar": "المرافق", "type": "currency"},
            {"name": "food",                "label_en": "Food",            "label_ar": "الغذاء", "type": "currency"},
            {"name": "education",           "label_en": "Education",       "label_ar": "التعليم", "type": "currency"},
            {"name": "health",              "label_en": "Health",          "label_ar": "الصحة", "type": "currency"},
            {"name": "other_expenses",      "label_en": "Other Expenses",  "label_ar": "مصاريف إضافية", "type": "currency"},
            {"name": "is_accepted",         "label_en": "Accepted",        "label_ar": "مستحقة للكفالة", "type": "bool"},
            {"name": "notes",               "label_en": "Notes",           "label_ar": "ملاحظات", "type": "longtext"},
        ],
        "computed": [
            {"name": "total_income",   "label_en": "Total Income",   "label_ar": "إجمالي الدخل",  "formula": "salary + side_income + gov_support_daman + gov_support_tadamun + gov_support_child"},
            {"name": "total_expenses", "label_en": "Total Expenses", "label_ar": "إجمالي المصاريف", "formula": "rent + utilities + food + education + health + other_expenses"},
            {"name": "net_income",     "label_en": "Net Income",     "label_ar": "صافي الدخل",     "formula": "total_income - total_expenses"},
        ],
    },
    "document": {
        "table": "documents",
        "title_en": "Add Document", "title_ar": "إضافة مستند",
        "fields": [
            {"name": "document_type_id", "label_en": "Document Type", "label_ar": "نوع المستند", "type": "link", "target": "document_types", "required": True},
            {"name": "owner_type",       "label_en": "Owner Type",    "label_ar": "نوع المالك", "type": "select", "options": ["persons", "orphans", "families", "sponsorships"], "required": True},
            {"name": "owner_id",         "label_en": "Owner ID",      "label_ar": "معرف المالك", "type": "number", "required": True},
            {"name": "path",             "label_en": "File Path",     "label_ar": "مسار الملف", "type": "text"},
            {"name": "issue_date",       "label_en": "Issue Date",    "label_ar": "تاريخ الإصدار", "type": "date"},
            {"name": "expiry_date",      "label_en": "Expiry Date",   "label_ar": "تاريخ الانتهاء", "type": "date"},
            {"name": "reference",        "label_en": "Reference",     "label_ar": "الرقم المرجعي", "type": "text"},
            {"name": "notes",            "label_en": "Notes",         "label_ar": "ملاحظات", "type": "longtext"},
        ],
    },
}


def main():
    out = Path(__file__).resolve().parent.parent / "exports" / "forms_spec.json"
    out.parent.mkdir(exist_ok=True)
    spec = {"_meta": {"version": 1, "languages": ["en", "ar"],
                      "note": "Single source of truth for ODS/Excel/Tkinter forms. See NORMALIZATION_ERPNEXT_PLAN.md §6."},
            "forms": FORMS}
    out.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out} — {len(FORMS)} forms")


if __name__ == "__main__":
    main()
