import frappe

class GSPProvider:
    def __init__(self):
        self.mock = frappe.conf.get("gsp_mock_mode", 1)

    def search_taxpayer(self, gstin):
        if gstin.endswith("Z0"):
            return {"gstin": gstin, "sts": "Cancelled", "dty": "Regular", "cxdt": "2026-01-01"}
        return {"gstin": gstin, "sts": "Active", "dty": "Regular", "cxdt": None}

    def track_returns(self, gstin, financial_year):
        if gstin.endswith("Z9"):
            return {"EFiledlist": [{"rtntype": "GSTR1", "ret_prd": "102026", "status": "Filed"}]}
        return {"EFiledlist": [{"rtntype": "GSTR3B", "ret_prd": "102026", "status": "Filed"}]}

    def request_gstn_otp(self, gstin, username):
        return {"status": "OTP sent (Mock Mode - enter 123456)"}

    def verify_gstn_otp(self, gstin, username, otp):
        return {"auth_token": "mock_gstn_session_token_30d"}

    def get_gstr2b(self, gstin, return_period, gstn_auth_token, file_num=None):
        sample_pis = frappe.db.sql("""
            SELECT s.tax_id AS ctin, pi.bill_no AS inum, pi.grand_total AS val
            FROM `tabPurchase Invoice` pi
            JOIN `tabSupplier` s ON pi.supplier = s.name
            WHERE pi.docstatus = 1 AND s.tax_id IS NOT NULL AND s.tax_id != ''
            LIMIT 20
        """, as_dict=True)
        b2b = [{"ctin": r.ctin, "inv": [{"inum": r.inum or "INV-001", "val": r.val, "itcavl": "Y"}]} for r in sample_pis]
        return {"docdata": {"b2b": b2b}}
