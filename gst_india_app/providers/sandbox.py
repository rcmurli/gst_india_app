import json
import urllib.request
import frappe
from frappe.utils import flt

GSTN_DTY_TO_STATUTORY_CATEGORY = {
    "Regular": "1. Regular",
    "Composition": "3. Composition - Goods (1.5 Crore)",
    "Casual Taxable Person": "6. Casual Taxable Person",
    "Non-Resident Taxable Person": "7. Non-Resident Taxable Person",
    "Input Service Distributor (ISD)": "8. ISD (Input Service Distributor)",
    "SEZ Unit": "9. Suppliers to SEZ (Sec 24(x) & 52)",
    "SEZ Developer": "9. Suppliers to SEZ (Sec 24(x) & 52)",
    "UN Body / Embassy": "11. UIN Holders",
    "OIDAR": "12. OIDAR Service Providers",
    "Tax Collector (E-Commerce)": "13. E-Commerce Operators / TCS Collector",
}

class GSPProvider:
    """
    Unified GSP Intermediary Adapter (Sandbox.co.in / GSTN).
    Set `gsp_mock_mode: 0`, `gsp_api_key`, and `gsp_api_secret` in site_config.json for live GSTN calls.
    """
    def __init__(self):
        self.mock = int(frappe.conf.get("gsp_mock_mode", 1))
        self.base_url = frappe.conf.get("gsp_base_url", "https://sandbox.co.in")
        self.api_key = frappe.conf.get("gsp_api_key", "")
        self.api_secret = frappe.conf.get("gsp_api_secret", "")

    def _live_access_token(self):
        cache_key = "gst_india_gsp_jwt"
        cached = frappe.cache().get_value(cache_key)
        if cached:
            return cached
        req = urllib.request.Request(
            f"{self.base_url}/authenticate",
            method="POST",
            headers={"x-api-key": self.api_key, "x-api-secret": self.api_secret, "x-api-version": "1.0"},
        )
        res = json.loads(urllib.request.urlopen(req, timeout=12).read().decode())
        token = res.get("access_token") or res.get("data", {}).get("access_token")
        if token:
            frappe.cache().set_value(cache_key, token, expires_in_sec=43200)
        return token

    def _live_get(self, path):
        token = self._live_access_token()
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            headers={"Authorization": token, "x-api-key": self.api_key, "x-api-version": "1.0"},
        )
        return json.loads(urllib.request.urlopen(req, timeout=15).read().decode())

    def search_taxpayer(self, gstin):
        gstin = (gstin or "").strip().upper()
        if not self.mock and self.api_key:
            raw = self._live_get(f"/gst/compliance/tax-payer/gsp/search?gstin={gstin}")
            data = raw.get("data", raw)
            dty = data.get("dty", "Regular")
            return {
                "gstin": gstin,
                "sts": data.get("sts", "Active"),
                "dty": dty,
                "legal_name": data.get("lgnm", ""),
                "trade_name": data.get("tradeNam", ""),
                "statutory_category": GSTN_DTY_TO_STATUTORY_CATEGORY.get(dty, "1. Regular"),
                "cxdt": data.get("cxdt"),
                "source": "LIVE_GSTN",
            }

        # Smart Mock Mode (reflects 14th-char 'C' TCS vs 'Z0' Cancelled vs 'Z' Regular)
        if gstin.endswith("Z0"):
            return {"gstin": gstin, "sts": "Cancelled", "dty": "Regular", "statutory_category": "1. Regular", "cxdt": "2026-01-01", "source": "MOCK_GSTN"}
        if len(gstin) == 15 and gstin[13] == "C":
            return {"gstin": gstin, "sts": "Active", "dty": "Tax Collector (E-Commerce)", "statutory_category": "13. E-Commerce Operators / TCS Collector", "cxdt": None, "source": "MOCK_GSTN"}
        return {"gstin": gstin, "sts": "Active", "dty": "Regular", "statutory_category": "1. Regular", "cxdt": None, "source": "MOCK_GSTN"}

    def track_returns(self, gstin, financial_year):
        if not self.mock and self.api_key:
            raw = self._live_get(f"/gst/compliance/tax-payer/gsp/track-returns?gstin={gstin}&fy={financial_year}")
            return raw.get("data", raw)
        if gstin.endswith("Z9"):
            return {"EFiledlist": [{"rtntype": "GSTR1", "ret_prd": "102026", "status": "Filed"}]}
        return {"EFiledlist": [{"rtntype": "GSTR3B", "ret_prd": "102026", "status": "Filed"}]}

    def request_gstn_otp(self, gstin, username):
        if not self.mock and self.api_key:
            req = urllib.request.Request(
                f"{self.base_url}/gst/compliance/tax-payer/gsp/authenticate?gstin={gstin}&username={username}",
                method="POST",
                headers={"Authorization": self._live_access_token(), "x-api-key": self.api_key, "x-api-version": "1.0"},
            )
            return json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
        return {"status": "OTP sent (Mock Mode - enter 123456)"}

    def verify_gstn_otp(self, gstin, username, otp):
        if not self.mock and self.api_key:
            req = urllib.request.Request(
                f"{self.base_url}/gst/compliance/tax-payer/gsp/authenticate/verify?gstin={gstin}&username={username}&otp={otp}",
                method="POST",
                headers={"Authorization": self._live_access_token(), "x-api-key": self.api_key, "x-api-version": "1.0"},
            )
            res = json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
            return {"auth_token": res.get("data", {}).get("auth_token", "")}
        return {"auth_token": "mock_gstn_session_token_30d"}

    def save_gstr1_payload(self, gstin, return_period, gstn_auth_token, payload):
        if not self.mock and self.api_key and gstn_auth_token:
            req = urllib.request.Request(
                f"{self.base_url}/gst/compliance/tax-payer/gsp/gstr-1/save",
                method="PUT",
                data=json.dumps(payload).encode(),
                headers={
                    "Authorization": self._live_access_token(),
                    "x-api-key": self.api_key,
                    "x-gstn-auth-token": gstn_auth_token,
                    "Content-Type": "application/json",
                },
            )
            return json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
        inv_count = len(payload.get("b2b", [])) + len(payload.get("b2cs", []))
        return {"status": "SAVED_TO_GSTN", "reference_id": f"GSTN-GSTR1-{return_period}-{inv_count}", "source": "MOCK_GSTN"}

    def get_gstr2b(self, gstin, return_period, gstn_auth_token, file_num=None):
        if not self.mock and self.api_key and gstn_auth_token:
            raw = self._live_get(f"/gst/compliance/tax-payer/gsp/gstr-2b?gstin={gstin}&ret_period={return_period}")
            return raw.get("data", raw)
        sample_pis = frappe.db.sql("""
            SELECT COALESCE(NULLIF(a.gstin, ''), s.tax_id) AS ctin, pi.bill_no AS inum, pi.grand_total AS val
            FROM `tabPurchase Invoice` pi
            JOIN `tabSupplier` s ON pi.supplier = s.name
            LEFT JOIN `tabAddress` a ON pi.supplier_address = a.name
            WHERE pi.docstatus = 1 AND COALESCE(NULLIF(a.gstin, ''), s.tax_id) != ''
            LIMIT 20
        """, as_dict=True)
        b2b = [{"ctin": r.ctin, "inv": [{"inum": r.inum or "INV-001", "val": flt(r.val), "itcavl": "Y"}]} for r in sample_pis]
        return {"docdata": {"b2b": b2b}}
