# Copyright (c) 2026, SWE Pioneers
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class Family(Document):
    def validate(self):
        if not self.is_new():
            self.number_of_children = count_children(self.name)


def count_children(family):
    return frappe.db.count("Beneficiary", {"family": family, "is_active": 1})


def refresh_child_count(family):
    if family and frappe.db.exists("Family", family):
        frappe.db.set_value("Family", family,
                            "number_of_children", count_children(family))
