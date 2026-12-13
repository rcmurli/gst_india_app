import frappe
from frappe.utils import flt, nowdate, now_datetime

def _ts_id():
    return now_datetime().strftime("%Y%m%d%H%M%S%f")

def propagate_order_parent_and_child_id(doc, method=None):
    """
    Leaves ERPNext's legacy naming series untouched.
    Inherits transaction parent_id from Purchase Order / Sales Order
    and assigns a unique child_id (yyyymmddhhmmssffffff) per invoice/receipt.
    """
    if not getattr(doc, "parent_id", None):
        for row in getattr(doc, "items", []):
            if getattr(row, "purchase_order", None):
                p_id = frappe.db.get_value("Purchase Order", row.purchase_order, "parent_id")
                if p_id:
                    doc.parent_id = p_id
                    break
            if getattr(row, "sales_order", None):
                p_id = frappe.db.get_value("Sales Order", row.sales_order, "parent_id")
                if p_id:
                    doc.parent_id = p_id
                    break
        if not getattr(doc, "parent_id", None):
            doc.parent_id = _ts_id()

    if not getattr(doc, "child_id", None):
        doc.child_id = _ts_id()

def on_handover_submit(doc, method=None):
    """Called by stores_app / movement_app on handover/receipt submit."""
    linked_pis = {getattr(row, "purchase_invoice", None) for row in getattr(doc, "items", [])}
    linked_pis.discard(None)
    for pi_name in linked_pis:
        frappe.db.set_value("Purchase Invoice", pi_name, {
            "handover_verified_by_stores_logistics": 1,
            "handover_doc_ref": f"{doc.doctype}:{doc.name}",
            "goods_or_services_received": 1,
        })
        evaluate_and_release_itc(pi_name)

def tag_transit_gl_on_submit(doc, method=None):
    """Stamps (parent_id, child_id) on Goods/Services in Transit - GST debit entry."""
    if frappe.db.get_value("Company", doc.company, "country") != "India":
        return
    transit_acc = frappe.db.get_value("Company", doc.company, "gst_in_transit_account")
    if transit_acc and doc.parent_id and doc.child_id:
        frappe.db.sql("""
            UPDATE `tabGL Entry`
            SET remarks = CONCAT(IFNULL(remarks, ''), ' | PID:', %s, ' | CID:', %s)
            WHERE voucher_type = 'Purchase Invoice' AND voucher_no = %s AND account = %s
        """, (doc.parent_id, doc.child_id, doc.name, transit_acc))

@frappe.whitelist()
def evaluate_and_release_itc(purchase_invoice_name):
    """Credits Goods/Services in Transit - GST with the EXACT SAME (parent_id, child_id)."""
    pi = frappe.get_doc("Purchase Invoice", purchase_invoice_name)
    if pi.docstatus != 1 or getattr(pi, "itc_release_je", None):
        return getattr(pi, "itc_release_je", None)

    passed = all([
        getattr(pi, "handover_verified_by_stores_logistics", 0) == 1,
        getattr(pi, "invoice_received_by_buyer", 0) == 1,
        getattr(pi, "supplier_gstin_status_snapshot", "") == "Active",
        getattr(pi, "gstr2b_match_status", "") == "Matched",
        getattr(pi, "sec38_restricted", 0) == 0,
        getattr(pi, "supplier_gstr3b_filed", 0) == 1,
    ])
    if not passed:
        return None

    comp = frappe.get_doc("Company", pi.company)
    transit_acc, eligible_acc = comp.get("gst_in_transit_account"), comp.get("gst_eligible_input_account")
    tax_amt = flt(pi.total_taxes_and_charges)
    if not transit_acc or not eligible_acc or tax_amt <= 0:
        return None

    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = pi.company
    je.posting_date = nowdate()
    je.parent_id = pi.parent_id
    je.child_id = pi.child_id
    je.user_remark = f"ITC Cleared | PID:{pi.parent_id} | CID:{pi.child_id} | Inv:{pi.bill_no}"

    je.append("accounts", {
        "account": transit_acc, "credit_in_account_currency": tax_amt,
        "reference_type": "Purchase Invoice", "reference_name": pi.name,
        "user_remark": f"PID:{pi.parent_id} | CID:{pi.child_id}",
    })
    je.append("accounts", {
        "account": eligible_acc, "debit_in_account_currency": tax_amt,
        "reference_type": "Purchase Invoice", "reference_name": pi.name,
        "user_remark": f"PID:{pi.parent_id} | CID:{pi.child_id}",
    })
    je.insert(ignore_permissions=True)
    je.submit()

    frappe.db.set_value("Purchase Invoice", pi.name, {"itc_release_je": je.name, "buyer_itc_claim_status": "Eligible to Claim"})
    return je.name


def on_purchase_invoice_cancel(doc, method=None):
    """Reverses ITC status and cancels linked ITC release Journal Entry when Purchase Invoice is cancelled."""
    release_je = getattr(doc, "itc_release_je", None)
    if release_je and frappe.db.exists("Journal Entry", {"name": release_je, "docstatus": 1}):
        je_doc = frappe.get_doc("Journal Entry", release_je)
        je_doc.flags.ignore_permissions = True
        je_doc.cancel()
    if frappe.db.has_column("Purchase Invoice", "buyer_itc_claim_status"):
        frappe.db.set_value("Purchase Invoice", doc.name, "buyer_itc_claim_status", "Cancelled")
