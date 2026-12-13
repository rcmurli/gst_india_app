import frappe
from erpnext.accounts.party import set_taxes as get_tax_template

SLAB_MAP = {
    "Delivery Charges": 5.0,
    "Transporter Courier Service": 5.0,
    "KUHL Prima A1 BLDC Fan": 18.0,
    "USB Type C Cable 100W": 18.0,
    "Protect Promise Fee": 18.0,
}

def resolve_india_gst(doc, method=None):
    origin_sc = get_addr_state(
        doc.company_address or doc.dispatch_address_name if doc.doctype == "Sales Invoice"
        else doc.supplier_address
    )
    dest_sc = get_addr_state(
        doc.shipping_address_name or doc.customer_address if doc.doctype == "Sales Invoice"
        else doc.shipping_address or doc.billing_address
    )
    rec_gstin = get_addr_gstin(
        doc.customer_address if doc.doctype == "Sales Invoice" else doc.billing_address
    )
    is_b2b = bool(rec_gstin)
    payer = getattr(doc, "transport_gst_payer", "Not Applicable") or "Not Applicable"

    pos_sc = (rec_gstin[:2] if is_b2b else origin_sc) if payer != "Not Applicable" else dest_sc
    if not origin_sc or not pos_sc:
        return

    doc.place_of_supply_code = pos_sc
    tenant_sc = get_addr_state(doc.company_address if doc.doctype == "Sales Invoice" else doc.billing_address)

    if payer == "Exempt / Unregistered Non-GTA":
        doc.tax_category = "Zero-Rated / Exempt"
    elif payer == "Recipient - RCM (5%)":
        doc.tax_category = "In-State RCM" if origin_sc == pos_sc else "Out-of-State RCM"
    elif doc.doctype == "Purchase Invoice" and not is_b2b and origin_sc == pos_sc and origin_sc != tenant_sc:
        doc.tax_category = "Ineligible-Local"
    else:
        doc.tax_category = "In-State" if origin_sc == pos_sc else "Out-of-State"

    party = doc.customer if doc.doctype == "Sales Invoice" else doc.supplier
    party_type = "Customer" if doc.doctype == "Sales Invoice" else "Supplier"
    tpl = get_tax_template(
        party, party_type, doc.posting_date, doc.company,
        billing_address=doc.customer_address if doc.doctype == "Sales Invoice" else doc.billing_address,
        shipping_address=doc.shipping_address_name if doc.doctype == "Sales Invoice" else doc.shipping_address,
        tax_category=doc.tax_category,
    )
    if tpl:
        doc.taxes_and_charges = tpl
        doc.set("taxes", [])
        doc.set_taxes()

    for d in doc.items:
        d.item_tax_template = None
        d.item_tax_rate = "{}"

    first_item = next(iter(doc.items), None)
    slab = SLAB_MAP.get(first_item.item_code, 18.0) if first_item else 18.0
    if doc.tax_category == "Zero-Rated / Exempt":
        slab = 0.0

    for t in doc.taxes:
        t.charge_type = "On Net Total"
        if "RCM" in (doc.tax_category or ""):
            continue
        if "CGST" in t.account_head or "SGST" in t.account_head:
            t.rate = slab / 2.0
            t.description = f"{'CGST' if 'CGST' in t.account_head else 'SGST'} @ {t.rate}%"
        elif "IGST" in t.account_head:
            t.rate = slab
            t.description = f"IGST @ {t.rate}%"
        elif "Ineligible" in t.account_head:
            t.rate = slab
            t.description = f"Ineligible Local GST (CGST+SGST) @ {t.rate}%"

    doc.calculate_taxes_and_totals()

def get_addr_state(addr):
    if not addr:
        return None
    gstin, sc = frappe.db.get_value("Address", addr, ["gstin", "gst_state_code"]) or (None, None)
    return gstin[:2] if gstin and len(gstin) >= 2 else sc

def get_addr_gstin(addr):
    return frappe.db.get_value("Address", addr, "gstin") if addr else None
