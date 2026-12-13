import frappe
from frappe.utils import flt

@frappe.whitelist()
def generate_gst_return_summary(company, from_date, to_date):
    comp_gstin = frappe.db.get_value("Company", company, "tax_id") or ""
    has_pos = frappe.db.has_column("Sales Invoice", "place_of_supply_code")
    pos_expr = "COALESCE(si.place_of_supply_code, a.gst_state_code, '')" if has_pos else "COALESCE(a.gst_state_code, '')"

    sales = frappe.db.sql(f"""
        SELECT si.name, si.posting_date, si.customer, si.net_total, si.total_taxes_and_charges, si.grand_total,
               COALESCE(NULLIF(a.gstin, ''), c.tax_id, '') AS recipient_gstin,
               {pos_expr} AS pos
        FROM `tabSales Invoice` si
        LEFT JOIN `tabCustomer` c ON si.customer = c.name
        LEFT JOIN `tabAddress` a ON si.customer_address = a.name
        WHERE si.company = %s AND si.docstatus = 1 AND si.posting_date BETWEEN %s AND %s
        ORDER BY si.posting_date ASC
    """, (company, from_date, to_date), as_dict=True)

    b2b_sales = [s for s in sales if len(s.recipient_gstin) == 15]
    b2c_sales = [s for s in sales if len(s.recipient_gstin) != 15]

    itc_col = "COALESCE(pi.buyer_itc_claim_status, 'Pending Evaluation')" if frappe.db.has_column("Purchase Invoice", "buyer_itc_claim_status") else "'Pending Evaluation'"
    g2b_col = "COALESCE(pi.gstr2b_match_status, 'Unmatched')" if frappe.db.has_column("Purchase Invoice", "gstr2b_match_status") else "'Unmatched'"

    purchases = frappe.db.sql(f"""
        SELECT pi.name, pi.bill_no, pi.posting_date, pi.supplier, pi.net_total, pi.total_taxes_and_charges,
               COALESCE(NULLIF(a.gstin, ''), s.tax_id, '') AS supplier_gstin,
               {itc_col} AS itc_status,
               {g2b_col} AS gstr2b_status
        FROM `tabPurchase Invoice` pi
        LEFT JOIN `tabSupplier` s ON pi.supplier = s.name
        LEFT JOIN `tabAddress` a ON pi.supplier_address = a.name
        WHERE pi.company = %s AND pi.docstatus = 1 AND pi.posting_date BETWEEN %s AND %s
        ORDER BY pi.posting_date ASC
    """, (company, from_date, to_date), as_dict=True)

    eligible_itc = sum(flt(p.total_taxes_and_charges) for p in purchases if p.itc_status == "Eligible to Claim")
    deferred_itc = sum(flt(p.total_taxes_and_charges) for p in purchases if p.itc_status != "Eligible to Claim")

    abbr = frappe.get_cached_value("Company", company, "abbr")
    tcs_acc = f"TCS Receivable - GSTR-8 - {abbr}"
    tcs_entries = []
    tcs_total = 0.0
    if frappe.db.exists("Account", tcs_acc):
        tcs_entries = frappe.db.sql("""
            SELECT posting_date, voucher_no, debit, credit, remarks
            FROM `tabGL Entry`
            WHERE company = %s AND account = %s AND is_cancelled = 0 AND posting_date BETWEEN %s AND %s
        """, (company, tcs_acc, from_date, to_date), as_dict=True)
        tcs_total = sum(flt(e.debit) - flt(e.credit) for e in tcs_entries)

    return {
        "company": company,
        "gstin": comp_gstin,
        "period": f"{from_date} to {to_date}",
        "gstr1": {
            "b2b_count": len(b2b_sales),
            "b2b_taxable": round(sum(flt(s.net_total) for s in b2b_sales), 2),
            "b2b_tax": round(sum(flt(s.total_taxes_and_charges) for s in b2b_sales), 2),
            "b2c_count": len(b2c_sales),
            "b2c_taxable": round(sum(flt(s.net_total) for s in b2c_sales), 2),
            "b2c_tax": round(sum(flt(s.total_taxes_and_charges) for s in b2c_sales), 2),
            "invoices": sales,
        },
        "gstr3b_itc": {
            "total_purchases": len(purchases),
            "eligible_itc_4a": round(eligible_itc, 2),
            "deferred_or_blocked_itc": round(deferred_itc, 2),
            "invoices": purchases,
        },
        "gstr8_tcs": {
            "tcs_receivable_cash_ledger": round(tcs_total, 2),
            "entries": tcs_entries,
        },
    }
