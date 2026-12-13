import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def after_install():
    custom_fields = {
        "Company": [
            {"fieldname": "gst_section", "label": "India GST Configuration", "fieldtype": "Section Break", "insert_after": "tax_id"},
            {"fieldname": "gst_portal_username", "label": "GST Portal Username", "fieldtype": "Data", "insert_after": "gst_section"},
            {"fieldname": "gst_auth_token", "label": "GST Auth Token", "fieldtype": "Password", "insert_after": "gst_portal_username"},
            {"fieldname": "gst_token_expiry", "label": "GST Token Expiry", "fieldtype": "Datetime", "insert_after": "gst_auth_token"},
        ],
        "Supplier": [
            {"fieldname": "gst_compliance_section", "label": "India GST Verification", "fieldtype": "Section Break", "insert_after": "tax_id"},
            {"fieldname": "gstin_status", "label": "GSTIN Status", "fieldtype": "Select", "options": "\nActive\nCancelled\nSuspended\nInvalid", "read_only": 1, "insert_after": "gst_compliance_section"},
            {"fieldname": "gst_taxpayer_type", "label": "GST Taxpayer Type", "fieldtype": "Data", "read_only": 1, "insert_after": "gstin_status"},
            {"fieldname": "gstin_cancellation_date", "label": "GSTIN Cancellation Date", "fieldtype": "Date", "read_only": 1, "insert_after": "gst_taxpayer_type"},
            {"fieldname": "last_gst_verified_on", "label": "Last GST Verified On", "fieldtype": "Datetime", "read_only": 1, "insert_after": "gstin_cancellation_date"},
        ],
        "Purchase Invoice": [
            {"fieldname": "gst_itc_section", "label": "GST ITC Verification", "fieldtype": "Section Break", "insert_after": "bill_date"},
            {"fieldname": "supplier_gstin_status_snapshot", "label": "Supplier GSTIN Status (At Booking)", "fieldtype": "Data", "read_only": 1, "insert_after": "gst_itc_section"},
            {"fieldname": "gstr2b_match_status", "label": "GSTR-2B Match Status", "fieldtype": "Select", "options": "\nPending\nMatched\nMismatch\nNot in 2B", "default": "Pending", "read_only": 1, "insert_after": "supplier_gstin_status_snapshot"},
            {"fieldname": "supplier_gstr3b_filed", "label": "Supplier GSTR-3B Filed", "fieldtype": "Check", "read_only": 1, "insert_after": "gstr2b_match_status"},
        ],
    }
    create_custom_fields(custom_fields, update=True)
    frappe.db.commit()
