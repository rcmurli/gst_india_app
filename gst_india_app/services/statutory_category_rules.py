import frappe
from frappe import _
from frappe.utils import date_diff, nowdate

GST_16_CATEGORY_MATRIX = {
    "1. Regular": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": False, "return_forms": ["GSTR-1", "GSTR-2B", "GSTR-3B"], "rule_summary": "Standard B2B/B2C taxable supplier; full ITC eligible u/s 16(2) & 17(5)."},
    "2. Unregistered Intra-State - States40 (<40 Lakhs)": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": [], "rule_summary": "Exempt below Rs 40L (goods); cannot charge GST; buyer cannot claim ITC."},
    "3. Composition - Goods (1.5 Crore)": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": ["CMP-08", "GSTR-4"], "rule_summary": "Sec 10(1) Bill of Supply without tax; buyer ITC barred u/s 17(5)(e)."},
    "4. Composition - Goods (75 Lakhs)": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": ["CMP-08", "GSTR-4"], "rule_summary": "Special Category States Composition (Rs 75L); buyer ITC barred u/s 17(5)(e)."},
    "5. Composition - Services (50 Lakhs)": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": ["CMP-08", "GSTR-4"], "rule_summary": "Sec 10(2A) Composition Services (Rs 50L); buyer ITC barred u/s 17(5)(e)."},
    "6. Casual Taxable Person": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": False, "return_forms": ["GSTR-1", "GSTR-3B"], "rule_summary": "Sec 24(i) & 27 temporary registration; charges tax; buyer ITC allowed."},
    "7. Non-Resident Taxable Person": {"can_charge_tax": True, "buyer_itc_allowed": False, "rcm_applicable": True, "return_forms": ["GSTR-5"], "rule_summary": "Sec 24(v) & 27 NRTP; files GSTR-5; regular B2B buyers cannot claim ITC."},
    "8. ISD (Input Service Distributor)": {"can_charge_tax": False, "buyer_itc_allowed": True, "rcm_applicable": False, "return_forms": ["GSTR-6"], "rule_summary": "Sec 20 ISD distributes common service ITC to branch GSTINs via GSTR-6."},
    "9. Suppliers to SEZ (Sec 24(x) & 52)": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": False, "return_forms": ["GSTR-1", "GSTR-3B"], "rule_summary": "Zero-rated supply u/s 16 IGST Act (with LUT or on payment of IGST)."},
    "10. Suppliers from SEZ": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": True, "return_forms": ["Bill of Entry", "GSTR-2B"], "rule_summary": "Supply from SEZ to DTA treated as import; IGST paid via Bill of Entry."},
    "11. UIN Holders": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": ["GSTR-11"], "rule_summary": "UN/Embassy UIN holder claims refund via GSTR-11."},
    "12. OIDAR Service Providers": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": True, "return_forms": ["GSTR-5A", "GSTR-3B"], "rule_summary": "Sec 14 IGST: B2C taxed via GSTR-5A; B2B recipient pays IGST under RCM & claims ITC."},
    "13. E-Commerce Operators / TCS Collector": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": ["GSTR-8"], "rule_summary": "Sec 52 TCS Collector ('C' 14th char GSTIN); 1% TCS to Cash Ledger (not ITC)."},
    "14. Platform Facilitating Notified Services (Sec 9(5))": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": False, "return_forms": ["GSTR-1", "GSTR-3B"], "rule_summary": "Sec 9(5) deemed supplier for transport, hotel, housekeeping & restaurant."},
    "15. E-Commerce Suppliers (Sec 24(ix))": {"can_charge_tax": True, "buyer_itc_allowed": True, "rcm_applicable": False, "return_forms": ["GSTR-1", "GSTR-3B"], "rule_summary": "Mandatory registration u/s 24(ix) selling through ECO; reconciles with GSTR-8."},
    "16. Unregistered Intra-State - States20 (<20 Lakhs)": {"can_charge_tax": False, "buyer_itc_allowed": False, "rcm_applicable": False, "return_forms": [], "rule_summary": "Exempt below Rs 20L (services/special states); no tax; no buyer ITC."},
}

SEC_17_5_BLOCKED_PREFIXES = ("8703", "9963", "9993", "9996")

def get_category_rule(category):
    return GST_16_CATEGORY_MATRIX.get((category or "").strip(), GST_16_CATEGORY_MATRIX["1. Regular"])

def evaluate_all_7_itc_conditions(pi_doc):
    sup_cat = frappe.db.get_value("Address", pi_doc.supplier_address, "gst_statutory_category") if getattr(pi_doc, "supplier_address", None) else None
    if not sup_cat and getattr(pi_doc, "supplier", None):
        sup_cat = frappe.db.get_value("Supplier", pi_doc.supplier, "gst_statutory_category")

    cat_rule = get_category_rule(sup_cat)
    has_valid_inv = bool(getattr(pi_doc, "bill_no", None)) and getattr(pi_doc, "invoice_received_by_buyer", 1) == 1
    active_gstin = getattr(pi_doc, "supplier_gstin_status_snapshot", "Active") == "Active"

    c1 = has_valid_inv and active_gstin and cat_rule["buyer_itc_allowed"]
    c2 = getattr(pi_doc, "gstr2b_match_status", "") == "Matched"
    c3 = getattr(pi_doc, "handover_verified_by_stores_logistics", 0) == 1 or getattr(pi_doc, "goods_or_services_received", 0) == 1
    c4 = getattr(pi_doc, "sec38_restricted", 0) == 0
    c5 = getattr(pi_doc, "supplier_gstr3b_filed", 0) == 1

    comp_cat = frappe.db.get_value("Company", pi_doc.company, "gst_statutory_category") or "1. Regular"
    c6 = not any(k in comp_cat for k in ("Composition", "Unregistered", "UIN"))

    bill_dt = getattr(pi_doc, "bill_date", None) or pi_doc.posting_date
    days_elapsed = date_diff(nowdate(), bill_dt) if bill_dt else 0
    within_180_days = (getattr(pi_doc, "outstanding_amount", 0) <= 0.01) or (days_elapsed <= 180)

    has_17_5_block = bool(getattr(pi_doc, "sec17_5_blocked", 0))
    if not has_17_5_block:
        for row in getattr(pi_doc, "items", []):
            hsn = str(getattr(row, "gst_hsn_code", "") or frappe.db.get_value("Item", row.item_code, "custom_hsn_code") or "")
            if any(hsn.startswith(p) for p in SEC_17_5_BLOCKED_PREFIXES):
                has_17_5_block = True
                break
    c7 = within_180_days and (not has_17_5_block)

    conditions = {"itc_c1": int(c1), "itc_c2": int(c2), "itc_c3": int(c3), "itc_c4": int(c4), "itc_c5": int(c5), "itc_c6": int(c6), "itc_c7": int(c7)}
    reasons = []
    if not cat_rule["buyer_itc_allowed"]:
        reasons.append(f"Supplier category '{sup_cat}' bars buyer ITC")
    if not active_gstin:
        reasons.append("Supplier GSTIN not Active")
    if not c2:
        reasons.append("Sec 16(2)(aa): Not Matched in GSTR-2B")
    if not c3:
        reasons.append("Sec 16(2)(b): GRN/Handover pending")
    if not c4:
        reasons.append("Sec 16(2)(ba): Restricted u/s 38")
    if not c5:
        reasons.append("Sec 16(2)(c): Supplier GSTR-3B not filed")
    if not c6:
        reasons.append(f"Sec 16(2)(d): Buyer category '{comp_cat}' ineligible")
    if not within_180_days:
        reasons.append(f"2nd Proviso Sec 16(2): Unpaid > 180 days ({days_elapsed}d)")
    if has_17_5_block:
        reasons.append("Sec 17(5): Blocked credit item/HSN")

    return {"eligible": all(conditions.values()), "conditions": conditions, "supplier_category": sup_cat or "1. Regular", "reasons": reasons}

@frappe.whitelist()
def get_all_16_categories_and_itc_rules():
    return {
        "categories": GST_16_CATEGORY_MATRIX,
        "itc_conditions": [
            {"code": "itc_c1", "section": "Sec 16(2)(a)", "title": "Valid Tax Invoice & Active Regular/SEZ Category"},
            {"code": "itc_c2", "section": "Sec 16(2)(aa)", "title": "Reflected & Matched in GSTR-2B"},
            {"code": "itc_c3", "section": "Sec 16(2)(b)", "title": "Goods / Services Actually Received (GRN Verified)"},
            {"code": "itc_c4", "section": "Sec 16(2)(ba)", "title": "Not Restricted u/s 38 in GSTR-2B"},
            {"code": "itc_c5", "section": "Sec 16(2)(c)", "title": "Tax Paid to Govt by Supplier (GSTR-3B Filed)"},
            {"code": "itc_c6", "section": "Sec 16(2)(d)", "title": "Claimed in Buyer GSTR-3B Return"},
            {"code": "itc_c7", "section": "2nd Proviso Sec 16(2) & Sec 17(5)", "title": "Paid <= 180 Days & Not Blocked u/s 17(5)"},
        ],
    }
