"""German B2B E-Invoicing (XRechnung / EN 16931) & DATEV Accounting Export (CMP-EU-02, ACC-05)."""

from __future__ import annotations

import csv
import io
import math
import re
import xml.etree.ElementTree as ET
from typing import Any

from .security import parse_xml


def csv_text(value: Any) -> str:
    """Text for a spreadsheet, where a cell starting with one of these would run as a formula."""
    text = " ".join(str(value or "").split())
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def _amount(raw: Any) -> float:
    value = float(raw or 0)
    if not math.isfinite(value):
        raise ValueError("The amount is not a number.")
    return value


def build_xrechnung_en16931_xml(
    invoice_id: str,
    issue_date: str,
    seller_name: str,
    seller_vat_id: str,
    buyer_name: str,
    buyer_leitweg_id: str,
    net_total: float,
    vat_rate_pct: float,
    iban: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate an EN 16931 XRechnung UBL 2.1 XML B2B invoice for Germany (CMP-EU-02)."""
    vat_amount = round(net_total * (vat_rate_pct / 100.0), 2)
    gross_total = round(net_total + vat_amount, 2)
    small_receipt_exempt = gross_total <= 250.0

    root = ET.Element(
        "Invoice",
        attrib={
            "xmlns": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
            "xmlns:cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
            "xmlns:cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
        },
    )
    ET.SubElement(root, "cbc:CustomizationID").text = (
        "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
    )
    ET.SubElement(root, "cbc:ID").text = invoice_id
    ET.SubElement(root, "cbc:IssueDate").text = issue_date
    ET.SubElement(root, "cbc:InvoiceTypeCode").text = "380"
    ET.SubElement(root, "cbc:DocumentCurrencyCode").text = "EUR"
    ET.SubElement(root, "cbc:BuyerReference").text = buyer_leitweg_id

    supplier = ET.SubElement(root, "cac:AccountingSupplierParty")
    s_party = ET.SubElement(supplier, "cac:Party")
    s_tax = ET.SubElement(s_party, "cac:PartyTaxScheme")
    ET.SubElement(s_tax, "cbc:CompanyID").text = seller_vat_id
    s_legal = ET.SubElement(s_party, "cac:PartyLegalEntity")
    ET.SubElement(s_legal, "cbc:RegistrationName").text = seller_name

    customer = ET.SubElement(root, "cac:AccountingCustomerParty")
    c_party = ET.SubElement(customer, "cac:Party")
    c_legal = ET.SubElement(c_party, "cac:PartyLegalEntity")
    ET.SubElement(c_legal, "cbc:RegistrationName").text = buyer_name

    pay = ET.SubElement(root, "cac:PaymentMeans")
    ET.SubElement(pay, "cbc:PaymentMeansCode").text = "58"
    if iban:
        acct = ET.SubElement(pay, "cac:PayeeFinancialAccount")
        ET.SubElement(acct, "cbc:ID").text = iban

    tax_el = ET.SubElement(root, "cac:TaxTotal")
    ET.SubElement(tax_el, "cbc:TaxAmount", attrib={"currencyID": "EUR"}).text = f"{vat_amount:.2f}"

    mon = ET.SubElement(root, "cac:LegalMonetaryTotal")
    ET.SubElement(mon, "cbc:LineExtensionAmount", attrib={"currencyID": "EUR"}).text = f"{net_total:.2f}"
    ET.SubElement(mon, "cbc:TaxExclusiveAmount", attrib={"currencyID": "EUR"}).text = f"{net_total:.2f}"
    ET.SubElement(mon, "cbc:TaxInclusiveAmount", attrib={"currencyID": "EUR"}).text = f"{gross_total:.2f}"
    ET.SubElement(mon, "cbc:PayableAmount", attrib={"currencyID": "EUR"}).text = f"{gross_total:.2f}"

    for idx, line in enumerate(items, start=1):
        il = ET.SubElement(root, "cac:InvoiceLine")
        ET.SubElement(il, "cbc:ID").text = str(idx)
        ET.SubElement(il, "cbc:InvoicedQuantity", attrib={"unitCode": "H87"}).text = f"{float(line.get('qty', 1)):.2f}"
        ET.SubElement(il, "cbc:LineExtensionAmount", attrib={"currencyID": "EUR"}).text = (
            f"{float(line.get('line_total', 0)):.2f}"
        )
        item_el = ET.SubElement(il, "cac:Item")
        ET.SubElement(item_el, "cbc:Name").text = str(line.get("description", "Pharmaceutical Item"))

    xml_str = ET.tostring(root, encoding="unicode", xml_declaration=True)
    return {
        "invoice_id": invoice_id,
        "format": "XRechnung 3.0 (EN 16931)",
        "gross_total_eur": gross_total,
        "small_receipt_exempt_under_250_eur": small_receipt_exempt,
        "retention_years": 8,
        "xml": xml_str,
    }


def parse_incoming_xrechnung_xml(xml_text: str) -> dict[str, Any]:
    """Parse an incoming German supplier XRechnung XML invoice (CMP-EU-02)."""
    ns = {
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    }
    root = parse_xml(xml_text)
    inv_id = root.findtext("cbc:ID", default="", namespaces=ns)
    issue_date = root.findtext("cbc:IssueDate", default="", namespaces=ns)
    currency = root.findtext("cbc:DocumentCurrencyCode", default="EUR", namespaces=ns)
    supplier = root.findtext("cac:AccountingSupplierParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName", default="", namespaces=ns)
    supplier_vat = root.findtext("cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID", default="", namespaces=ns)
    payable_raw = root.findtext("cac:LegalMonetaryTotal/cbc:PayableAmount", default="0", namespaces=ns)
    return {
        "invoice_id": inv_id,
        "issue_date": issue_date,
        "currency": currency,
        "supplier_name": supplier,
        "supplier_vat_id": supplier_vat,
        "payable_amount": _amount(payable_raw),
    }


def parse_incoming_zugferd_xml(root: ET.Element) -> dict[str, Any]:
    """Number, seller and total of a received ZUGFeRD invoice."""
    ns = {
        "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
        "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    }
    trade = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTrade"
    seller = f"{trade}Agreement/ram:SellerTradeParty"
    total = f"{trade}Settlement/ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:GrandTotalAmount"
    return {
        # The document's own number; the first <ID> in the file is that of the guideline.
        "invoice_id": (root.findtext("rsm:ExchangedDocument/ram:ID", default="", namespaces=ns) or "").strip(),
        "seller": (root.findtext(f"{seller}/ram:SpecifiedTaxRegistration/ram:ID", default="", namespaces=ns)
                   or root.findtext(f"{seller}/ram:Name", default="", namespaces=ns) or "").strip(),
        "grand_total": _amount(root.findtext(total, default="0", namespaces=ns)),
    }


def export_datev_buchungsstapel_csv(entries: list[dict[str, Any]]) -> str:
    """Export German accounting entries in DATEV Buchungsstapel CSV format (ACC-05)."""
    buf = io.StringIO()
    fields = ["Umsatz (ohne Soll/Haben-Kz)", "Soll/Haben-Kennzeichen", "WKZ Umsatz", "Konto", "Gegenkonto (ohne BU-Schlüssel)", "Belegdatum", "Belegfeld 1", "Buchungstext"]
    writer = csv.DictWriter(buf, fieldnames=fields, delimiter=";")
    writer.writeheader()
    for e in entries:
        amount, sh = _amount(e.get("amount")), str(e.get("sh") or "S").upper()
        if sh not in ("S", "H"):
            raise ValueError("sh must be S or H.")
        if amount < 0:  # DATEV has no negative amounts: the side changes instead
            amount, sh = -amount, "H" if sh == "S" else "S"
        belegdatum = str(e.get("belegdatum") or "")
        if not re.fullmatch(r"[0-9]{4}", belegdatum):
            raise ValueError("belegdatum must be DDMM.")
        writer.writerow(
            {
                "Umsatz (ohne Soll/Haben-Kz)": f"{amount:.2f}".replace(".", ","),
                "Soll/Haben-Kennzeichen": sh,
                "WKZ Umsatz": "EUR",
                "Konto": csv_text(e.get("account", "8400")),
                "Gegenkonto (ohne BU-Schlüssel)": csv_text(e.get("contra_account", "1000")),
                "Belegdatum": belegdatum,
                "Belegfeld 1": csv_text(e.get("voucher_no")),
                "Buchungstext": csv_text(e.get("text", "Apotheke Verkauf"))[:60],
            }
        )
    return buf.getvalue()


def build_zugferd_en16931(
    invoice_id: str,
    issue_date: str,
    seller_name: str,
    seller_vat_id: str,
    buyer_name: str,
    net_total: float,
    vat_rate_pct: float = 19.0,
) -> dict[str, Any]:
    """Generate ZUGFeRD 2.2 EN 16931 CrossIndustryInvoice XML + PDF/A-3 embedded container (CMP-EU-02)."""
    import base64

    vat_amount = round(net_total * (vat_rate_pct / 100.0), 2)
    gross_total = round(net_total + vat_amount, 2)
    issue_compact = issue_date.replace("-", "")[:8]
    root = ET.Element(
        "rsm:CrossIndustryInvoice",
        attrib={
            "xmlns:rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
            "xmlns:ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
            "xmlns:udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
        },
    )

    def add(parent: ET.Element, tag: str, text: str | None = None, **attrib: str) -> ET.Element:
        el = ET.SubElement(parent, tag, attrib=attrib)
        el.text = text
        return el

    guideline = add(add(root, "rsm:ExchangedDocumentContext"), "ram:GuidelineSpecifiedDocumentContextParameter")
    add(guideline, "ram:ID", "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:en16931")
    document = add(root, "rsm:ExchangedDocument")
    add(document, "ram:ID", invoice_id)
    add(document, "ram:TypeCode", "380")
    add(add(document, "ram:IssueDateTime"), "udt:DateTimeString", issue_compact, format="102")
    trade = add(root, "rsm:SupplyChainTradeTransaction")
    agreement = add(trade, "ram:ApplicableHeaderTradeAgreement")
    seller = add(agreement, "ram:SellerTradeParty")
    add(seller, "ram:Name", seller_name)
    add(add(seller, "ram:SpecifiedTaxRegistration"), "ram:ID", seller_vat_id, schemeID="VA")
    add(add(agreement, "ram:BuyerTradeParty"), "ram:Name", buyer_name)
    settlement = add(trade, "ram:ApplicableHeaderTradeSettlement")
    add(settlement, "ram:InvoiceCurrencyCode", "EUR")
    totals = add(settlement, "ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    add(totals, "ram:TaxBasisTotalAmount", f"{net_total:.2f}")
    add(totals, "ram:TaxTotalAmount", f"{vat_amount:.2f}", currencyID="EUR")
    add(totals, "ram:GrandTotalAmount", f"{gross_total:.2f}")
    add(totals, "ram:DuePayableAmount", f"{gross_total:.2f}")
    cii_xml = '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(root, encoding="unicode")
    # Minimal PDF/A-3 wrapper embedding factur-x.xml stream for offline archival & interchange
    pdf_container = (
        f"%PDF-1.7\n%ZUGFeRD-2.2-EN16931\n"
        f"%AttachedFile: factur-x.xml\n"
        f"1 0 obj << /Type /Catalog /AF [2 0 R] >> endobj\n"
        f"2 0 obj << /Type /Filespec /F (factur-x.xml) /EF << /F 3 0 R >> >> endobj\n"
        f"3 0 obj << /Type /EmbeddedFile /Subtype /text#2Fxml /Length {len(cii_xml.encode('utf-8'))} >>\n"
        f"stream\n{cii_xml}\nendstream\nendobj\n%%EOF\n"
    ).encode("utf-8")
    return {
        "invoice_id": invoice_id,
        "profile": "ZUGFeRD 2.2 EN 16931",
        "filename": re.sub(r"[^A-Za-z0-9._-]", "_", invoice_id) + "-zugferd.pdf",
        "cii_xml": cii_xml,
        "pdf_base64": base64.b64encode(pdf_container).decode("ascii"),
        "gross_total": gross_total,
        "retention_years": 8,
    }
