# Copyright (c) 2026, SWE Pioneers
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class Sponsorship(Document):
    def validate(self):
        if self.end_date and getdate(self.end_date) < getdate(self.start_date):
            frappe.throw(_("End Date cannot be before Start Date"))

        # ponytail: naive single-currency check against criteria; revisit if
        # sponsorships in multiple currencies ever coexist
        criteria = frappe.get_single("Eligibility Criteria")
        if criteria.min_amount and flt(self.amount) < flt(criteria.min_amount):
            frappe.throw(_("Amount is below the minimum sponsorship amount ({0})")
                         .format(criteria.min_amount))
        if criteria.max_amount and flt(self.amount) > flt(criteria.max_amount):
            frappe.throw(_("Amount is above the maximum sponsorship amount ({0})")
                         .format(criteria.max_amount))
