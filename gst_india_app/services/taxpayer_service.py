import re
import frappe
from frappe.utils import now_datetime, getdate, add_to_date
from gst_india_app.providers.sandbox import GSPProvider

GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}[ZC][0-9A-Z]{1}$")
PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")

def is_indian_company(company):
    return bool(company and frappe.get_cached_value("Company", company, "country") == "India")

def parse_gstin_meta(gstin):
    g = (gstin or "").strip().upper()
    if not GSTIN_REGEX.match(g):
        return None
    return {
        "gstin": g,
        "state_code": g[:2],
        "pan": g[2:12],
        "reg_type": "TCS_COLLECTOR" if g[13] == "C" else "REGULAR",
    }

def validate_address_gstin(doc, method=None):
    if not getattr(doc, "gstin", None):
        return
    if doc.country and doc.country != "India":
        return

    meta = parse_gstin_meta(doc.gstin)
    if not meta:
        frappe.throw(f"Invalid Indian GSTIN format on Address: {doc.gstin}")

    doc.gstin = meta["gstin"]
    doc.gst_state_code = meta["state_code"]

    if meta["reg_type"] == "TCS_COLLECTOR":
        doc.gst_statutory_category = "13. E-Commerce Operators / TCS Collector"
    elif not getattr(doc, "gst_statutory_category", None):
        doc.gst_statutory_category = "1. Regular"

    linked_suppliers = [
        lnk.link_name for lnk in doc.get("links", []) if lnk.link_doctype == "Supplier"
    ]
    if not linked_suppliers:
        parent_supplier = frappe.db.get_value("Supplier", {"tax_id": meta["pan"]}, "name")
        if parent_supplier:
            doc.append("links", {
                "link_doctype": "Supplier",
                "link_name": parent_supplier
            })

def validate_supplier_gstin(doc, method=None):
    if not doc.tax_id:
        return
    val = doc.tax_id.strip().upper()
    doc.tax_id = val

    if PAN_REGEX.match(val):
        return

    if getattr(doc, "country", None) and doc.country != "India":
        return

    if not GSTIN_REGEX.match(val):
        if getattr(doc, "country", None) == "India":
            frappe.throw(f"Invalid Indian PAN (10-char) or GSTIN (15-char): {val}")
        return

    if doc.last_gst_verified_on and doc.last_gst_verified_on > add_to_date(now_datetime(), hours=-24):
        return

    data = GSPProvider().search_taxpayer(val)
    doc.gstin_status = data.get("sts") or "Invalid"
    doc.gst_taxpayer_type = data.get("dty")
    doc.gstin_cancellation_date = getdate(data["cxdt"]) if data.get("cxdt") else None
    doc.last_gst_verified_on = now_datetime()

def verify_purchase_invoice_supplier(doc, method=None):
    if not is_indian_company(doc.company):
        return

    addr_gstin = frappe.db.get_value("Address", doc.supplier_address, "gstin") if doc.supplier_address else None
    if addr_gstin:
        meta = parse_gstin_meta(addr_gstin)
        if not meta:
            frappe.throw(f"Invalid Supplier Address GSTIN: {addr_gstin}")
        if meta["reg_type"] == "TCS_COLLECTOR":
            frappe.throw(
                f"GSTIN {addr_gstin} is an E-Commerce TCS Collector registration (14th char 'C'). "
                "Do not book a regular B2B Purchase Invoice against a TCS GSTIN."
            )
        doc.supplier_gstin_status_snapshot = "Active"
        return

    supplier_tax_id = frappe.db.get_value("Supplier", doc.supplier, "tax_id")
    if not supplier_tax_id or PAN_REGEX.match(supplier_tax_id):
        return

    supplier_doc = frappe.get_doc("Supplier", doc.supplier)
    validate_supplier_gstin(supplier_doc)
    supplier_doc.save(ignore_permissions=True)
    doc.supplier_gstin_status_snapshot = supplier_doc.gstin_status

    if supplier_doc.gstin_status != "Active" and supplier_doc.gstin_cancellation_date:
        if getdate(supplier_doc.gstin_cancellation_date) <= getdate(doc.bill_date):
            frappe.throw(f"Supplier GSTIN {supplier_tax_id} cancelled on {supplier_doc.gstin_cancellation_date} (before bill date).")
