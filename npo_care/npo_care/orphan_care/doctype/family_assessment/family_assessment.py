# Copyright (c) 2026, SWE Pioneers
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

INCOME_FIELDS = ["salary", "side_income", "gov_support_daman",
                 "gov_support_tadamun", "gov_support_child"]
EXPENSE_FIELDS = ["rent", "utilities", "food", "education", "health",
                  "other_expenses"]


class FamilyAssessment(Document):
    def validate(self):
        self.total_income = sum(flt(self.get(f)) for f in INCOME_FIELDS)
        self.total_expenses = sum(flt(self.get(f)) for f in EXPENSE_FIELDS)
        self.net_income = self.total_income - self.total_expenses
        self.set_eligibility()

    def set_eligibility(self):
        """Auto-accept against Eligibility Criteria; when no criteria are
        configured, is_accepted stays whatever the reviewer set manually."""
        criteria = frappe.get_single("Eligibility Criteria")
        if not (criteria.max_children or criteria.max_net_income):
            return

        accepted = True
        if criteria.max_children:
            children = cint(frappe.db.get_value(
                "Family", self.family, "number_of_children"))
            accepted = accepted and children <= cint(criteria.max_children)
        if criteria.max_net_income:
            accepted = accepted and flt(self.net_income) <= flt(criteria.max_net_income)
        self.is_accepted = 1 if accepted else 0
