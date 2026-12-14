import base64
import io
import re
import frappe
from frappe.utils import flt
from PyPDF2 import PdfReader
from gst_india_app.services.taxpayer_service import parse_gstin_meta

GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]{1}[1-9A-Z]{1}[ZC]{1}[0-9A-Z]{1}\b")
HSN_RE = re.compile(r"\b(?:HSN|SAC)[:\s#-]*(\d{4,8})\b", re.IGNORECASE)
INV_NO_RE = re.compile(r"(?:Invoice\s*(?:No|Number|#)|Bill\s*No)[:\s#-]*([A-Z0-9/-]{4,25})", re.IGNORECASE)
DATE_RE = re.compile(r"\b(\d{2}[-/]\d{2}[-/]\d{4}|\d{4}-\d{2}-\d{2})\b")
AMOUNT_RE = re.compile(r"(?:Grand\s*Total|Total\s*Invoice\s*Value|Net\s*Payable|Total\s*Amount)[:\s₹Rs.]*([0-9,]+\.\d{2})", re.IGNORECASE)
TAXABLE_RE = re.compile(r"(?:Taxable\s*(?:Value|Amount)|Sub\s*Total|Net\s*Amount)[:\s₹Rs.]*([0-9,]+\.\d{2})", re.IGNORECASE)

KNOWN_FLIPKART_ENTITIES = {
    "AABCF8078M": "Flipkart India Private Limited (Wholesale B2B)",
    "AABCI1234F": "Flipkart Internet Private Limited (Marketplace / Fees / TCS)",
    "AADCI5678K": "Instakart Services Private Limited (Logistics / Ekart)",
}

def _extract_text_from_pdf_bytes(pdf_bytes):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    chunks = []
    for page in reader.pages:
        chunks.append(page.extract_text() or "")
    return "\n".join(chunks)

@frappe.whitelist()
def parse_b2b_invoice_pdf(company, pdf_base64="", raw_text=""):
    """
    Extracts Supplier GSTIN, Corporate PAN, State Branch, Role ('Z' Regular vs 'C' TCS),
    Invoice No, Date, HSN/SAC, Taxable Value & Grand Total from a Flipkart/B2B PDF.
    """
    text = (raw_text or "").strip()
    if pdf_base64:
        if "," in pdf_base64:
            pdf_base64 = pdf_base64.split(",", 1)[1]
        text = _extract_text_from_pdf_bytes(base64.b64decode(pdf_base64))

    upper_text = text.upper()
    comp_gstin = (frappe.db.get_value("Company", company, "tax_id") or "").strip().upper()
    comp_pan = comp_gstin[2:12] if len(comp_gstin) == 15 else ""

    # 1. Extract all 15-char GSTINs and filter out buyer's own Company GSTIN/PAN
    found_gstins = []
    for g in GSTIN_RE.findall(upper_text):
        if g == comp_gstin or (comp_pan and g[2:12] == comp_pan):
            continue
        if g not in found_gstins:
            found_gstins.append(g)

    supplier_gstin = found_gstins[0] if found_gstins else ""
    meta = parse_gstin_meta(supplier_gstin) if supplier_gstin else None

    # 2. Identify Flipkart entity / role ('Z' Regular vs 'C' Section 52 TCS Statement)
    detected_pan = meta["pan"] if meta else ""
    entity_hint = KNOWN_FLIPKART_ENTITIES.get(detected_pan, "")
    if not entity_hint:
        if "FLIPKART INTERNET" in upper_text:
            entity_hint = "Flipkart Internet Private Limited"
        elif "FLIPKART INDIA" in upper_text:
            entity_hint = "Flipkart India Private Limited"
        elif "INSTAKART" in upper_text:
            entity_hint = "Instakart Services Private Limited"

    doc_route = "GSTR-8 TCS Settlement" if (meta and meta["reg_type"] == "TCS_COLLECTOR") else "Purchase Invoice"

    # 3. Match existing Supplier & Address branch in ERPNext
    matched_supplier = None
    matched_supplier_name = None
    if supplier_gstin:
        addr_match = frappe.db.sql("""
            SELECT dl.link_name FROM `tabAddress` a
            INNER JOIN `tabDynamic Link` dl ON dl.parent = a.name
            WHERE a.gstin = %s AND dl.link_doctype = 'Supplier' LIMIT 1
        """, (supplier_gstin,), as_dict=True)
        if addr_match:
            matched_supplier = addr_match[0].link_name
        elif detected_pan:
            matched_supplier = frappe.db.get_value("Supplier", {"tax_id": detected_pan}, "name")

    if matched_supplier:
        matched_supplier_name = frappe.db.get_value("Supplier", matched_supplier, "supplier_name")

    inv_match = INV_NO_RE.search(text)
    dt_match = DATE_RE.search(text)
    hsn_list = list(dict.fromkeys(HSN_RE.findall(text)))
    taxable_match = TAXABLE_RE.search(text)
    total_match = AMOUNT_RE.search(text)

    taxable_val = flt(taxable_match.group(1).replace(",", "")) if taxable_match else 0.0
    grand_total = flt(total_match.group(1).replace(",", "")) if total_match else 0.0

    return {
        "supplier_gstin": supplier_gstin,
        "all_other_gstins": found_gstins,
        "corporate_pan": detected_pan,
        "state_code": meta["state_code"] if meta else "",
        "reg_type": meta["reg_type"] if meta else "",
        "entity_hint": entity_hint,
        "recommended_route": doc_route,
        "matched_supplier": matched_supplier,
        "matched_supplier_name": matched_supplier_name,
        "invoice_no": inv_match.group(1) if inv_match else "",
        "invoice_date": dt_match.group(1) if dt_match else "",
        "hsn_codes": hsn_list,
        "taxable_value": taxable_val,
        "grand_total": grand_total,
    }
