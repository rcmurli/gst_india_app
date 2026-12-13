import re
import frappe
from frappe.model.document import Document
from frappe.utils import flt

def _ensure_item_custom_fields():
    meta = frappe.get_meta("Item")
    specs = [
        {"fieldname": "custom_hsn_code", "label": "Custom HSN Code", "fieldtype": "Data", "insert_after": "item_group"},
        {"fieldname": "custom_gst_rate", "label": "Custom GST Rate", "fieldtype": "Float", "insert_after": "custom_hsn_code"},
        {"fieldname": "custom_gst_category", "label": "Custom GST Category", "fieldtype": "Data", "insert_after": "custom_gst_rate"},
        {"fieldname": "custom_hsn_confirmed", "label": "Custom HSN Confirmed", "fieldtype": "Check", "insert_after": "custom_gst_category"},
    ]
    created = False
    for s in specs:
        if not meta.has_field(s["fieldname"]):
            cf = frappe.get_doc({"doctype": "Custom Field", "dt": "Item", **s})
            cf.flags.ignore_permissions = True
            cf.insert(ignore_permissions=True)
            created = True
    if created:
        frappe.clear_cache(doctype="Item")

class GSTItemTaxRule(Document):
    def validate(self):
        self.hsn_code = (self.hsn_code or "").strip()
        if not re.match(r"^[0-9]{4,12}$", self.hsn_code):
            frappe.throw("HSN / SAC Code must be 4 to 12 numeric digits.")

        dup = frappe.db.exists("GST Item Tax Rule", {
            "item_code": self.item_code,
            "hsn_code": self.hsn_code,
            "gst_category": self.gst_category,
            "rate_rule": self.rate_rule,
            "itc_eligibility": self.itc_eligibility,
            "gst_rate": flt(self.gst_rate),
            "name": ["!=", self.name],
        })
        if dup:
            frappe.throw(f"Exact same GST Rule & Rate ({self.gst_rate}%) already exists in {dup}. Change the GST Rate to add a new rate revision.")

        if self.is_active:
            _ensure_item_custom_fields()
            vals = {
                "custom_hsn_code": self.hsn_code,
                "custom_gst_rate": flt(self.gst_rate),
                "custom_gst_category": self.gst_category,
                "custom_hsn_confirmed": 1,
            }
            meta = frappe.get_meta("Item")
            if meta.has_field("gst_hsn_code"):
                vals["gst_hsn_code"] = self.hsn_code
            frappe.db.set_value("Item", self.item_code, vals)
