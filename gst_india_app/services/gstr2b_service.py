import re
import frappe
from frappe.utils import now_datetime, add_days, flt, get_datetime
from gst_india_app.providers.sandbox import GSPProvider

def _normalize_inv_no(inv_no):
    return re.sub(r"[^A-Z0-9]", "", (inv_no or "").upper()).lstrip("0")

def _get_fy_from_period(ret_period):
    month, year = int(ret_period[:2]), int(ret_period[2:])
    start_year = year if month >= 4 else year - 1
    return f"{start_year}-{str(start_year + 1)[2:]}"

@frappe.whitelist()
def trigger_otp(company):
    comp = frappe.get_doc("Company", company)
    if not comp.tax_id or not comp.gst_portal_username:
        frappe.throw("Set Company GSTIN (tax_id) and GST Portal Username first.")
    return GSPProvider().request_gstn_otp(comp.tax_id, comp.gst_portal_username)

@frappe.whitelist()
def submit_otp(company, otp):
    comp = frappe.get_doc("Company", company)
    data = GSPProvider().verify_gstn_otp(comp.tax_id, comp.gst_portal_username, otp)
    comp.gst_auth_token = data.get("auth_token")
    comp.gst_token_expiry = add_days(now_datetime(), 29)
    comp.save(ignore_permissions=True)
    frappe.db.commit()
    return {"status": "Authenticated", "expires_on": comp.gst_token_expiry}

@frappe.whitelist()
def reconcile_gstr2b_and_3b(company, return_period):
    comp = frappe.get_doc("Company", company)
    if not comp.gst_auth_token or not comp.gst_token_expiry or get_datetime(comp.gst_token_expiry) < now_datetime():
        frappe.throw("GSTN session token expired. Authenticate via OTP first.")

    provider = GSPProvider()
    b2b_entries = provider.get_gstr2b(comp.tax_id, return_period, comp.get_password("gst_auth_token")).get("docdata", {}).get("b2b", [])
    fy = _get_fy_from_period(return_period)
    results = []

    for block in b2b_entries:
        supplier_gstin = block.get("ctin")
        filed_list = provider.track_returns(supplier_gstin, fy).get("EFiledlist", [])
        gstr3b_filed = any(r.get("rtntype") == "GSTR3B" and r.get("ret_prd") == return_period and r.get("status") == "Filed" for r in filed_list)

        erp_invs = frappe.db.sql("""
            SELECT pi.name, pi.bill_no, pi.grand_total FROM `tabPurchase Invoice` pi
            JOIN `tabSupplier` s ON pi.supplier = s.name
            LEFT JOIN `tabAddress` a ON pi.supplier_address = a.name
            WHERE pi.company = %s AND pi.docstatus = 1 AND COALESCE(NULLIF(a.gstin, ''), s.tax_id) = %s
        """, (company, supplier_gstin), as_dict=True)
        erp_map = {_normalize_inv_no(i.bill_no): i for i in erp_invs}

        for inv in block.get("inv", []):
            inv_no, portal_val = inv.get("inum"), flt(inv.get("val"))
            matched = erp_map.get(_normalize_inv_no(inv_no))
            if matched:
                status = "Matched" if abs(flt(matched.grand_total) - portal_val) <= 2.0 else "Mismatch"
                frappe.db.set_value("Purchase Invoice", matched.name, {"gstr2b_match_status": status, "supplier_gstr3b_filed": 1 if gstr3b_filed else 0})
                if status == "Matched" and gstr3b_filed:
                    from gst_india_app.services.cross_domain_itc import evaluate_and_release_itc
                    evaluate_and_release_itc(matched.name)
            else:
                status = "Not in Books"
            results.append({"supplier_gstin": supplier_gstin, "invoice_no": inv_no, "portal_amount": portal_val, "gstr3b_filed": gstr3b_filed, "erp_invoice": matched.name if matched else None, "status": status})

    frappe.db.commit()
    return results
