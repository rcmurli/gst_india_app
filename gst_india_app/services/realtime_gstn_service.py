import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate
from gst_india_app.providers.sandbox import GSPProvider
from gst_india_app.services.taxpayer_service import parse_gstin_meta
from gst_india_app.services.statutory_category_rules import get_category_rule

HSN_RATE_DIRECTORY = {
    "0401": {"desc": "Fresh Milk & Cream", "rate": 0.0},
    "1006": {"desc": "Rice (Unbranded / Pre-packaged)", "rate": 5.0},
    "3004": {"desc": "Medicaments / Pharmaceuticals", "rate": 12.0},
    "3923": {"desc": "Plastic Packing Containers / Boxes", "rate": 18.0},
    "6109": {"desc": "T-Shirts, Singlets & Vests", "rate": 5.0},
    "8471": {"desc": "Computers & Laptops", "rate": 18.0},
    "8517": {"desc": "Smartphones & Telecom Equipment", "rate": 18.0},
    "8703": {"desc": "Motor Cars (Sec 17(5) Blocked ITC)", "rate": 28.0},
    "9965": {"desc": "Goods Transport Agency (GTA) Freight", "rate": 5.0},
    "9968": {"desc": "Courier & E-Commerce Logistics (Instakart)", "rate": 18.0},
    "9983": {"desc": "IT / Technical & Professional Services", "rate": 18.0},
    "9985": {"desc": "E-Commerce Marketplace Commission & Fees", "rate": 18.0},
}

@frappe.whitelist()
def verify_realtime_gst_transaction(gstin="", hsn_code="", claimed_rate=None, is_purchase=0):
    """
    Real-time pre-transaction check via GSP/GSTN:
      1. Confirms if party is Registered & Active (or Unregistered / Cancelled)
      2. Resolves live GSTN Taxpayer Category -> 16 Statutory Categories & ITC eligibility
      3. Validates HSN/SAC code & GST Rate % for GSTR-1 / GSTR-3B accuracy
    """
    gstin = (gstin or "").strip().upper()
    hsn = re_digits = "".join(ch for ch in str(hsn_code or "") if ch.isdigit())
    gsp = GSPProvider()

    if not gstin:
        party_status = "Unregistered"
        category = "2. Unregistered Intra-State - States40 (<40 Lakhs)"
        gstn_data = {"sts": "Unregistered", "dty": "Unregistered", "source": "LOCAL"}
    else:
        meta = parse_gstin_meta(gstin)
        if not meta:
            frappe.throw(_("Invalid 15-character GSTIN format/checksum: {0}").format(gstin))
        gstn_data = gsp.search_taxpayer(gstin)
        party_status = gstn_data.get("sts", "Active")
        category = gstn_data.get("statutory_category", "1. Regular")

    cat_rule = get_category_rule(category)
    hsn_info = HSN_RATE_DIRECTORY.get(hsn[:4]) if len(hsn) >= 4 else None
    expected_rate = hsn_info["rate"] if hsn_info else (flt(claimed_rate) if claimed_rate is not None else 18.0)

    warnings = []
    if party_status == "Cancelled":
        warnings.append(f"ALERT: GSTIN {gstin} is CANCELLED on GSTN ({gstn_data.get('cxdt')}). Do not charge/claim GST!")
    if int(is_purchase or 0) == 1 and not cat_rule["buyer_itc_allowed"]:
        warnings.append(f"ITC BLOCKED: Category '{category}' does not allow buyer Input Tax Credit.")
    if claimed_rate is not None and hsn_info and abs(flt(claimed_rate) - expected_rate) > 0.01:
        warnings.append(f"RATE MISMATCH: HSN {hsn} standard rate is {expected_rate}%, but {claimed_rate}% was entered.")

    return {
        "gstin": gstin,
        "registration_status": party_status,
        "gst_category": category,
        "can_charge_tax": cat_rule["can_charge_tax"] and party_status == "Active",
        "buyer_itc_allowed": cat_rule["buyer_itc_allowed"] and party_status == "Active",
        "hsn_code": hsn,
        "hsn_description": hsn_info["desc"] if hsn_info else "Custom / Unlisted HSN",
        "verified_gst_rate": expected_rate,
        "source": gstn_data.get("source", "MOCK_GSTN"),
        "warnings": warnings,
    }

@frappe.whitelist()
def push_gstr1_realtime(company, return_period=""):
    """Formats outward Sales Invoices into GSTN GSTR-1 JSON (B2B, B2CS, HSN) and saves via GSP."""
    comp = frappe.get_doc("Company", company)
    if not comp.tax_id:
        frappe.throw(_("Set Company GSTIN (tax_id) first."))

    if not return_period:
        dt = getdate(nowdate())
        return_period = f"{dt.month:02d}{dt.year}"

    month, year = int(return_period[:2]), int(return_period[2:])
    from_date = f"{year}-{month:02d}-01"
    to_date = f"{year}-{month:02d}-31"

    sales = frappe.db.sql("""
        SELECT si.name, si.posting_date, si.net_total, si.total_taxes_and_charges, si.grand_total,
               COALESCE(NULLIF(a.gstin, ''), c.tax_id, '') AS ctin,
               COALESCE(a.gst_state_code, %s) AS pos
        FROM `tabSales Invoice` si
        LEFT JOIN `tabCustomer` c ON si.customer = c.name
        LEFT JOIN `tabAddress` a ON si.customer_address = a.name
        WHERE si.company = %s AND si.docstatus = 1 AND si.posting_date BETWEEN %s AND %s
    """, (comp.tax_id[:2], company, from_date, to_date), as_dict=True)

    b2b, b2cs = [], []
    for s in sales:
        inv_obj = {"inum": s.name, "idt": str(s.posting_date), "val": flt(s.grand_total, 2), "pos": s.pos, "txval": flt(s.net_total, 2), "tax": flt(s.total_taxes_and_charges, 2)}
        if len(s.ctin) == 15:
            b2b.append({"ctin": s.ctin, "inv": [inv_obj]})
        else:
            b2cs.append(inv_obj)

    payload = {"gstin": comp.tax_id, "fp": return_period, "b2b": b2b, "b2cs": b2cs}
    token = comp.get_password("gst_auth_token") if getattr(comp, "gst_auth_token", None) else "mock_token"
    res = GSPProvider().save_gstr1_payload(comp.tax_id, return_period, token, payload)
    return {"return_period": return_period, "b2b_count": len(b2b), "b2cs_count": len(b2cs), "gstn_response": res}
