# Copyright (c) 2026, SWE Pioneers
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import date_diff, nowdate

from npo_care.orphan_care.doctype.family.family import refresh_child_count


class Beneficiary(Document):
    def validate(self):
        if self.date_of_birth:
            self.is_adult = 1 if date_diff(nowdate(), self.date_of_birth) >= 18 * 365 else 0

    def on_update(self):
        refresh_child_count(self.family)
        before = self.get_doc_before_save()
        if before and before.family and before.family != self.family:
            refresh_child_count(before.family)

    def on_trash(self):
        refresh_child_count(self.family)
