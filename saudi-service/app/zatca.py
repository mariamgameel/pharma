"""ZATCA Phase 2 (Fatoora): UBL 2.1 XML, SHA-256 PIH Hash Chain, TLV QR Encoder, B2C <24h Reporting & B2B Clearance (CMP-SA-01)."""

from __future__ import annotations

import base64
import hashlib
import re
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

# ZATCA Phase 2 specification genesis PIH = base64(SHA256("0").hexdigest()) (88 chars)
ZATCA_GENESIS_PIH = base64.b64encode(hashlib.sha256(b"0").hexdigest().encode("ascii")).decode("ascii")


ENVIRONMENTS = ("sandbox", "simulation", "production")


def is_saudi_vat_number(value: str) -> bool:
    return bool(re.fullmatch(r"3[0-9]{13}3", value))


def encode_tlv_field(tag: int, value: str | bytes) -> bytes:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    if len(raw) > 255:  # the length is one byte; don't cut an Arabic letter in half
        raw = raw[:255].decode("utf-8", errors="ignore").encode("utf-8")
    return bytes([tag, len(raw)]) + raw


def build_zatca_phase2_qr(
    seller_name: str,
    vat_number: str,
    timestamp_iso: str,
    invoice_total: float,
    vat_total: float,
    xml_hash_b64: str,
    ecdsa_signature_b64: str = "SANDBOX_SIG",
    public_key_b64: str = "SANDBOX_PUBKEY",
    csid_stamp_signature_b64: str = "SANDBOX_CSID_STAMP",
) -> str:
    """Encode ZATCA Phase 2 TLV tags 1..9 (including Tag 9 CSID stamp signature) into Base64 QR string."""
    tlv = b"".join(
        [
            encode_tlv_field(1, seller_name),
            encode_tlv_field(2, vat_number),
            encode_tlv_field(3, timestamp_iso),
            encode_tlv_field(4, f"{invoice_total:.2f}"),
            encode_tlv_field(5, f"{vat_total:.2f}"),
            encode_tlv_field(6, xml_hash_b64),
            encode_tlv_field(7, ecdsa_signature_b64),
            encode_tlv_field(8, public_key_b64),
            encode_tlv_field(9, csid_stamp_signature_b64),
        ]
    )
    return base64.b64encode(tlv).decode("ascii")


def decode_zatca_tlv_qr(qr_b64: str) -> dict[int, str]:
    """Decode Base64 TLV QR payload into {tag: value} for verification."""
    raw = base64.b64decode(qr_b64)
    idx = 0
    fields: dict[int, str] = {}
    while idx + 2 <= len(raw):
        tag = raw[idx]
        length = raw[idx + 1]
        val = raw[idx + 2 : idx + 2 + length]
        fields[tag] = val.decode("utf-8", errors="replace")
        idx += 2 + length
    return fields


def build_ubl21_xml(
    invoice_number: str,
    invoice_uuid: str,
    issue_date: str,
    issue_time: str,
    invoice_subtype: str,  # "0200000" simplified B2C, "0100000" standard B2B
    seller_name: str,
    seller_vat_no: str,
    buyer_name: str,
    currency: str,
    icv: int,
    previous_invoice_hash: str,
    net_total: float,
    vat_total: float,
    grand_total: float,
    items: list[dict[str, Any]],
    original_invoice: str = "",
) -> str:
    """Build ZATCA-compliant UBL 2.1 XML invoice skeleton with ICV & PIH references."""
    root = ET.Element(
        "Invoice",
        attrib={
            "xmlns": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
            "xmlns:cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
            "xmlns:cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
        },
    )
    ET.SubElement(root, "cbc:ProfileID").text = "reporting:1.0"
    ET.SubElement(root, "cbc:ID").text = invoice_number
    ET.SubElement(root, "cbc:UUID").text = invoice_uuid
    ET.SubElement(root, "cbc:IssueDate").text = issue_date
    ET.SubElement(root, "cbc:IssueTime").text = issue_time
    type_code = ET.SubElement(root, "cbc:InvoiceTypeCode", attrib={"name": invoice_subtype})
    type_code.text = "381" if original_invoice else "388"  # 381: credit note
    ET.SubElement(root, "cbc:DocumentCurrencyCode").text = currency

    if original_invoice:
        billing = ET.SubElement(root, "cac:BillingReference")
        ET.SubElement(ET.SubElement(billing, "cac:InvoiceDocumentReference"), "cbc:ID").text = original_invoice

    # ICV & PIH AdditionalDocumentReferences
    icv_ref = ET.SubElement(root, "cac:AdditionalDocumentReference")
    ET.SubElement(icv_ref, "cbc:ID").text = "ICV"
    ET.SubElement(icv_ref, "cbc:UUID").text = str(icv)

    pih_ref = ET.SubElement(root, "cac:AdditionalDocumentReference")
    ET.SubElement(pih_ref, "cbc:ID").text = "PIH"
    att = ET.SubElement(pih_ref, "cac:Attachment")
    ET.SubElement(att, "cbc:EmbeddedDocumentBinaryObject", attrib={"mimeCode": "text/plain"}).text = previous_invoice_hash

    supplier = ET.SubElement(root, "cac:AccountingSupplierParty")
    party = ET.SubElement(supplier, "cac:Party")
    tax_scheme = ET.SubElement(party, "cac:PartyTaxScheme")
    ET.SubElement(tax_scheme, "cbc:CompanyID").text = seller_vat_no
    legal = ET.SubElement(party, "cac:PartyLegalEntity")
    ET.SubElement(legal, "cbc:RegistrationName").text = seller_name

    customer = ET.SubElement(root, "cac:AccountingCustomerParty")
    c_party = ET.SubElement(customer, "cac:Party")
    c_legal = ET.SubElement(c_party, "cac:PartyLegalEntity")
    ET.SubElement(c_legal, "cbc:RegistrationName").text = buyer_name

    tax_total_el = ET.SubElement(root, "cac:TaxTotal")
    ET.SubElement(tax_total_el, "cbc:TaxAmount", attrib={"currencyID": currency}).text = f"{vat_total:.2f}"

    monetary = ET.SubElement(root, "cac:LegalMonetaryTotal")
    ET.SubElement(monetary, "cbc:LineExtensionAmount", attrib={"currencyID": currency}).text = f"{net_total:.2f}"
    ET.SubElement(monetary, "cbc:TaxExclusiveAmount", attrib={"currencyID": currency}).text = f"{net_total:.2f}"
    ET.SubElement(monetary, "cbc:TaxInclusiveAmount", attrib={"currencyID": currency}).text = f"{grand_total:.2f}"
    ET.SubElement(monetary, "cbc:PayableAmount", attrib={"currencyID": currency}).text = f"{grand_total:.2f}"

    for idx, item in enumerate(items, start=1):
        line_el = ET.SubElement(root, "cac:InvoiceLine")
        ET.SubElement(line_el, "cbc:ID").text = str(idx)
        ET.SubElement(line_el, "cbc:InvoicedQuantity").text = f"{float(item.get('qty', 1)):.2f}"
        ET.SubElement(line_el, "cbc:LineExtensionAmount", attrib={"currencyID": currency}).text = (
            f"{float(item.get('line_total', 0)):.2f}"
        )
        item_el = ET.SubElement(line_el, "cac:Item")
        ET.SubElement(item_el, "cbc:Name").text = str(item.get("description") or item.get("item_code") or "Item")

    return ET.tostring(root, encoding="unicode", xml_declaration=True)


@dataclass
class ZatcaInvoiceResult:
    invoice_uuid: str
    icv: int
    invoice_hash_b64: str
    previous_invoice_hash: str
    qr_code_b64: str
    ubl_xml: str
    clearance_or_reporting_status: str
    within_24h_window: bool


def process_zatca_phase2_invoice(
    payload: dict[str, Any],
    icv: int,
    previous_invoice_hash: str = ZATCA_GENESIS_PIH,
) -> ZatcaInvoiceResult:
    now = datetime.now(timezone.utc)
    issued_raw = payload.get("issued_at") or now.isoformat()
    try:
        issued_dt = datetime.fromisoformat(str(issued_raw).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("issued_at is not a valid date and time.") from exc
    if issued_dt.tzinfo is None:
        issued_dt = issued_dt.replace(tzinfo=timezone.utc)

    age_hours = (now - issued_dt).total_seconds() / 3600.0
    within_24h = age_hours <= 24.0
    if age_hours < -5 / 60:
        raise ValueError("issued_at is in the future. Check the till's clock.")

    is_b2b = bool(payload.get("is_b2b", False))
    subtype = "0100000" if is_b2b else "0200000"
    inv_uuid = str(payload.get("uuid") or uuid.uuid4())
    iso_ts = issued_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    ubl_xml = build_ubl21_xml(
        invoice_number=str(payload["invoice_number"]),
        invoice_uuid=inv_uuid,
        issue_date=iso_ts[:10],
        issue_time=iso_ts[11:],
        invoice_subtype=subtype,
        seller_name=str(payload["seller_name"]),
        seller_vat_no=str(payload["seller_vat_no"]),
        buyer_name=str(payload.get("buyer_name", "Walk-in Patient")),
        currency=str(payload.get("currency", "SAR")),
        icv=icv,
        previous_invoice_hash=previous_invoice_hash,
        net_total=float(payload.get("net_total", 0)),
        vat_total=float(payload.get("vat_total", 0)),
        grand_total=float(payload.get("grand_total", 0)),
        items=payload.get("items", []),
        original_invoice=str(payload.get("original_invoice") or "") if payload.get("is_credit_note") else "",
    )
    xml_hash_b64 = base64.b64encode(hashlib.sha256(ubl_xml.encode("utf-8")).digest()).decode("ascii")
    qr_b64 = build_zatca_phase2_qr(
        seller_name=str(payload["seller_name"]),
        vat_number=str(payload["seller_vat_no"]),
        timestamp_iso=iso_ts,
        invoice_total=float(payload.get("grand_total", 0)),
        vat_total=float(payload.get("vat_total", 0)),
        xml_hash_b64=xml_hash_b64,
    )

    if not is_b2b and not within_24h:
        status = "rejected_24h_window_exceeded"
    else:
        status = "cleared_sandbox" if is_b2b else "reported_sandbox"

    return ZatcaInvoiceResult(
        invoice_uuid=inv_uuid,
        icv=icv,
        invoice_hash_b64=xml_hash_b64,
        previous_invoice_hash=previous_invoice_hash,
        qr_code_b64=qr_b64,
        ubl_xml=ubl_xml,
        clearance_or_reporting_status=status,
        within_24h_window=within_24h,
    )


def generate_zatca_csr(
    org_name: str,
    vat_no: str,
    branch_name: str,
    serial_number: str,
    invoice_types: str = "1100",
    environment: str = "sandbox",
) -> dict[str, Any]:
    """Build ZATCA Phase 2 CSR configuration & base64 payload for Compliance CSID onboarding (CMP-SA-01)."""
    clean_vat = vat_no.strip()
    if not is_saudi_vat_number(clean_vat):
        raise ValueError("Saudi VAT registration number must be 15 digits, starting and ending with 3.")
    if environment not in ENVIRONMENTS:
        raise ValueError(f"environment must be one of {', '.join(ENVIRONMENTS)}.")
    for label, value in (("org_name", org_name), ("branch_name", branch_name), ("serial_number", serial_number)):
        # The CSR settings are one per line, so a line break would add a setting.
        if not value.strip() or not value.isprintable() or (label == "serial_number" and "|" in value):
            raise ValueError(f"{label} is empty or contains characters that are not allowed.")
    config_lines = [
        f"csr.common.name={serial_number}",
        f"csr.serial.number=1-NEXUS|2-POS|3-{serial_number}",
        f"csr.organization.identifier={clean_vat}",
        f"csr.organization.unit.name={branch_name}",
        f"csr.organization.name={org_name}",
        "csr.country.name=SA",
        f"csr.invoice.type={invoice_types}",
        "csr.industry.business.category=Pharmacy",
    ]
    csr_config = "\n".join(config_lines)
    csr_b64 = base64.b64encode(csr_config.encode("utf-8")).decode("ascii")
    return {
        "environment": environment,
        "vat_no": clean_vat,
        "serial_number": serial_number,
        "csr_base64": csr_b64,
        "csr_config": csr_config,
    }


def issue_csid_onboarding(csr_base64: str, otp: str, stage: str = "compliance") -> dict[str, Any]:
    """Simulate/prepare ZATCA Compliance CSID & Production CSID onboarding exchange (CMP-SA-01)."""
    if stage not in ("compliance", "production"):
        raise ValueError("stage must be 'compliance' or 'production'.")
    if stage == "compliance" and not re.fullmatch(r"[0-9]{6}", otp.strip()):
        raise ValueError("A 6-digit Fatoora OTP is required for Compliance CSID onboarding.")
    token_seed = hashlib.sha256(f"{stage}:{csr_base64}:{otp}".encode("utf-8")).hexdigest()
    return {
        "stage": stage,
        "request_id": token_seed[:16].upper(),
        "binary_security_token": base64.b64encode(f"ZATCA-{stage.upper()}-{token_seed[:24]}".encode("utf-8")).decode("ascii"),
        "secret": token_seed[24:56],
        "status": f"{stage}_csid_issued_sandbox",
    }
