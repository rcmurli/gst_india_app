import frappe
from frappe import _
from frappe.utils import flt, getdate
from gst_india_app.services.taxpayer_service import parse_gstin_meta, is_indian_company

def ensure_account(company, abbr, account_name, parent_account, root_type="Asset", account_type=""):
    full_name = f"{account_name} - {abbr}"
    if not frappe.db.exists("Account", full_name):
        parent = parent_account if frappe.db.exists("Account", parent_account) else frappe.db.get_value(
            "Account", {"company": company, "root_type": root_type, "is_group": 1}, "name"
        )
        if parent:
            doc = frappe.get_doc({
                "doctype": "Account",
                "account_name": account_name,
                "parent_account": parent,
                "company": company,
                "root_type": root_type,
                "account_type": account_type,
                "is_group": 0,
            })
            doc.insert(ignore_permissions=True)
    return full_name

@frappe.whitelist()
def record_marketplace_tcs_settlement(
    company,
    posting_date,
    operator_supplier,
    tcs_gstin,
    gross_taxable_value,
    gross_settled_amount,
    seller_fee_amount=0.0,
    tcs_rate=1.0,
    customer=None,
    bank_account=None,
    clearing_account=None,
    fee_expense_account=None,
    reference_no="",
):
    if not is_indian_company(company):
        frappe.throw(_("GSTR-8 TCS Settlement applies only to Indian companies."))

    meta = parse_gstin_meta(tcs_gstin)
    if not meta or meta["reg_type"] != "TCS_COLLECTOR":
        frappe.throw(_("Invalid E-Commerce TCS GSTIN: {0}. 14th character must be 'C' (Section 52 TCS Collector).").format(tcs_gstin))

    parent_pan = frappe.db.get_value("Supplier", operator_supplier, "tax_id") if operator_supplier else None
    if parent_pan and len(parent_pan) == 10 and parent_pan != meta["pan"]:
        frappe.throw(_("TCS GSTIN PAN ({0}) does not match {1} Corporate PAN ({2}).").format(meta["pan"], operator_supplier, parent_pan))

    abbr = frappe.get_cached_value("Company", company, "abbr")
    curr_assets = f"Current Assets - {abbr}"
    tax_assets = f"Tax Assets - {abbr}" if frappe.db.exists("Account", f"Tax Assets - {abbr}") else curr_assets

    tcs_acc = ensure_account(company, abbr, "TCS Receivable - GSTR-8", tax_assets, "Asset", "Tax")
    bank_acc = bank_account or frappe.db.get_value("Company", company, "default_bank_account") or f"Cash - {abbr}"
    fee_acc = fee_expense_account or ensure_account(company, abbr, "Marketplace Commission & Fees", f"Indirect Expenses - {abbr}", "Expense", "")

    if customer:
        recv_acc = clearing_account or frappe.db.get_value("Company", company, "default_receivable_account") or f"Debtors - {abbr}"
    else:
        recv_acc = clearing_account or ensure_account(company, abbr, "Marketplace Settlement Clearing", curr_assets, "Asset", "")

    gross_taxable = flt(gross_taxable_value, 2)
    gross_settled = flt(gross_settled_amount, 2)
    fee_amt = flt(seller_fee_amount, 2)
    tcs_amt = flt(gross_taxable * (flt(tcs_rate) / 100.0), 2)
    net_bank = flt(gross_settled - fee_amt - tcs_amt, 2)

    if net_bank < 0:
        frappe.throw(_("Net bank payout cannot be negative (Gross: {0}, Fee: {1}, TCS: {2}).").format(gross_settled, fee_amt, tcs_amt))

    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = company
    je.posting_date = getdate(posting_date)
    je.cheque_no = reference_no or f"GSTR8-{meta['state_code']}-{meta['pan']}"
    je.cheque_date = getdate(posting_date)
    je.user_remark = f"GSTR-8 TCS Settlement | Operator: {operator_supplier} | TCS GSTIN: {meta['gstin']} | Taxable: {gross_taxable} | TCS @{tcs_rate}%: {tcs_amt}"

    if net_bank > 0:
        je.append("accounts", {"account": bank_acc, "debit_in_account_currency": net_bank})
    if tcs_amt > 0:
        je.append("accounts", {"account": tcs_acc, "debit_in_account_currency": tcs_amt})
    if fee_amt > 0:
        je.append("accounts", {"account": fee_acc, "debit_in_account_currency": fee_amt})

    credit_row = {"account": recv_acc, "credit_in_account_currency": gross_settled}
    if customer:
        credit_row["party_type"] = "Customer"
        credit_row["party"] = customer
    je.append("accounts", credit_row)

    je.insert(ignore_permissions=True)
    je.submit()
    return {
        "journal_entry": je.name,
        "tcs_gstin": meta["gstin"],
        "tcs_state_code": meta["state_code"],
        "tcs_amount": tcs_amt,
        "net_bank_payout": net_bank,
    }
