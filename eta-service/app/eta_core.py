"""Egypt ETA e-Receipt v1.2: official document structure, UUID, QR text and submission window (CMP-EG-01).

Follows https://sdk.invoicing.eta.gov.eg - /documents/receipt-v1-2/, /main-calculations/,
/document-serialization-approach/ and /receiptissuancefaq/.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

ETA_PORTAL_BASE_LIVE = "https://invoicing.eta.gov.eg/receipts/search"
ETA_PORTAL_BASE_PREPROD = "https://preprod.invoicing.eta.gov.eg/receipts/search"

SUBMISSION_HOURS = 24.0
# A corrected receipt that names the one it replaces has longer ("amendment without reference").
CORRECTION_HOURS = 72.0
# From this total on, the buyer's name and national ID are required.
BUYER_ID_THRESHOLD = 150_000


class MissingDetails(ValueError):
    """The pharmacy has to fill something in before the tax authority can accept this receipt."""

    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__("Missing: " + "; ".join(missing))


def serialize_eta_canonical(obj: Any) -> str:
    """The authority's text form of a document: upper-case names and untouched values, each in double quotes.

    A list is introduced by its name, and the name is repeated before every element.
    """
    if not isinstance(obj, dict):
        return f'"{obj}"'
    parts: list[str] = []
    for key, value in obj.items():
        name = f'"{key.upper()}"'
        parts.append(name)
        if isinstance(value, list):
            parts.extend(name + serialize_eta_canonical(item) for item in value)
        else:
            parts.append(serialize_eta_canonical(value))
    return "".join(parts)


def generate_eta_receipt_uuid(receipt_doc: dict[str, Any]) -> str:
    """SHA-256 of the serialized receipt, with its own uuid present but empty."""
    blank = {**receipt_doc, "header": {**receipt_doc["header"], "uuid": ""}}
    return hashlib.sha256(serialize_eta_canonical(blank).encode("utf-8")).hexdigest()


def build_eta_qr_url(uuid: str, issued_at_utc: str, total: float, rin: str, preprod: bool = True) -> str:
    base = ETA_PORTAL_BASE_PREPROD if preprod else ETA_PORTAL_BASE_LIVE
    return f"{base}/{uuid}/share/{issued_at_utc}#Total:{total:.2f},IssuerRIN:{rin}"


def check_24h_submission_window(
    issued_at: datetime, now: datetime | None = None, limit_hours: float = SUBMISSION_HOURS
) -> tuple[bool, float]:
    """ETA rejects receipts submitted more than 24 hours after issue time or future-dated beyond 5 minutes."""
    current = now or datetime.now(timezone.utc)
    if issued_at.tzinfo is None:
        issued_at = issued_at.replace(tzinfo=timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    age_hours = (current - issued_at).total_seconds() / 3600.0
    return (-0.083 <= age_hours <= limit_hours), round(age_hours, 2)


def _iso_utc(raw: str) -> tuple[datetime, str]:
    issued = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    issued = issued.astimezone(timezone.utc)
    return issued, issued.strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value: Any, limit: int) -> str:
    """Quotes, backslashes and line breaks are written differently by different JSON tools, which would change the UUID."""
    cleaned = str(value or "").replace('"', "'").replace("\\", "/")
    return re.sub(r"\s+", " ", cleaned).strip()[:limit]


def is_gs1_code(code: str) -> bool:
    """A 8-14 digit barcode number whose check digit is right."""
    if not re.fullmatch(r"\d{8}|\d{12,14}", code):
        return False
    digits = [int(c) for c in reversed(code)]
    return sum(d * (3 if i % 2 else 1) for i, d in enumerate(digits)) % 10 == 0


def tax_code_type(code: str) -> str | None:
    """EGS codes look like EG-<tax number>-<own code>; anything else must be a GS1 barcode number."""
    if re.fullmatch(r"EG-\d+-\S+", code):
        return "EGS"
    return "GS1" if is_gs1_code(code) else None


def _estimated_lines_total(items: list[dict[str, Any]]) -> float:
    """Server-calculated receipt total from line items so client total_amount cannot bypass BUYER_ID_THRESHOLD."""
    total = 0.0
    for item in items:
        try:
            qty = float(item.get("qty", 0))
            net = float(item.get("net", 0))
            gross = float(item.get("gross", net))
            rate = float(item.get("vat_rate") or 0)
        except (TypeError, ValueError):
            continue
        if qty <= 0 or net < 0 or rate < 0:
            continue
        effective_gross = max(gross, net)
        unit_price = round(effective_gross / qty, 5)
        total_sale = round(qty * unit_price, 5)
        discount = round(total_sale - net, 5)
        if discount < 0.005:
            net = total_sale
        tax = round(net * rate / 100.0, 2)
        total += round(net + tax, 5)
    return round(total, 5)


def find_missing(payload: dict[str, Any], calculated_total: float | None = None) -> list[str]:
    seller = payload.get("seller") or {}
    missing: list[str] = []
    if not re.fullmatch(r"\d{9}", str(seller.get("rin") or "")):
        missing.append("Company: Tax ID (9 digits)")
    if not re.fullmatch(r"\d{4}", str(seller.get("activity_code") or "")):
        missing.append("Company: Tax Activity Code (4 digits)")
    for key, label in (
        ("branch_code", "Tax Branch Code"),
        ("governorate", "State (governorate)"),
        ("city", "City"),
        ("street", "Address Line 1 (street)"),
        ("building", "Building Number"),
    ):
        if not str(seller.get(key) or "").strip():
            missing.append(f"Branch warehouse: {label}")
    if not str((payload.get("device") or {}).get("serial") or "").strip():
        missing.append("POS Device Registry: ETA Registered POS Serial")
    if not payload.get("items"):
        missing.append("Receipt: at least one item")
    if payload.get("is_return") and not (payload.get("original_uuid") or payload.get("original_issued_at")):
        missing.append("Return: the sale it belongs to")
    for item in payload.get("items") or []:
        if not tax_code_type(str(item.get("tax_code") or "")):
            entry = f"Item {item.get('item_code')}: Tax Item Code (EGS or GS1)"
            if entry not in missing:
                missing.append(entry)
    effective_total = calculated_total if calculated_total is not None else _estimated_lines_total(payload.get("items") or [])
    if effective_total >= BUYER_ID_THRESHOLD and not (
        payload.get("buyer_name") and re.fullmatch(r"\d{14}", str(payload.get("buyer_national_id") or ""))
    ):
        missing.append("Customer: name and 14-digit National ID (sales of 150,000 EGP or more)")
    return missing


def _line(item: dict[str, Any]) -> dict[str, Any]:
    """One receipt line. The authority recalculates every figure, so each is derived from the ones before it."""
    raw_qty = float(item["qty"])
    raw_net = float(item["net"])
    raw_gross = float(item["gross"])
    raw_rate = float(item.get("vat_rate") or 0)
    if raw_qty <= 0:
        raise ValueError(f"Item {item.get('item_code')}: qty must be > 0.")
    if raw_net < 0:
        raise ValueError(f"Item {item.get('item_code')}: net must be >= 0.")
    if raw_gross < 0:
        raise ValueError(f"Item {item.get('item_code')}: gross must be >= 0.")
    if raw_rate < 0:
        raise ValueError(f"Item {item.get('item_code')}: vat_rate must be >= 0.")
    qty = round(raw_qty, 5)
    net = round(raw_net, 5)
    gross = max(round(raw_gross, 5), net)
    unit_price = round(gross / qty, 5)
    total_sale = round(qty * unit_price, 5)
    discount = round(total_sale - net, 5)
    if discount < 0.005:  # rounding, not a discount
        discount, net = 0.0, total_sale
    rate = round(raw_rate, 2)
    tax = round(net * rate / 100, 2)
    if rate:
        sub_type = "V009" if rate == 14 else "V010"
    else:
        sub_type = item.get("vat_free_reason") or "V003"
    return {
        "internalCode": _text(item["item_code"], 50),
        "description": _text(item.get("description") or item["item_code"], 500),
        "itemType": tax_code_type(item["tax_code"]),
        "itemCode": item["tax_code"],
        "unitType": item.get("unit") or "EA",
        "quantity": qty,
        "unitPrice": unit_price,
        "netSale": net,
        "totalSale": total_sale,
        "total": round(net + tax, 5),
        **({"commercialDiscountData": [{"amount": discount, "description": "Discount"}]} if discount else {}),
        "taxableItems": [{"taxType": "T1", "amount": tax, "subType": sub_type, "rate": rate}],
    }


@dataclass
class EtaReceipt:
    uuid: str
    qr_url: str
    issued_at: datetime
    document: dict[str, Any]


def build_eta_receipt_document(
    payload: dict[str, Any], previous_uuid: str = "", preprod: bool = True, replaces_uuid: str = "", original_known: bool = True
) -> EtaReceipt:
    """Build the official JSON. Raises MissingDetails when the pharmacy has to fill something in first.

    `replaces_uuid`: an earlier version of this same receipt that was refused.
    `original_known`: for a return, whether the sale itself was reported to this same system.
    """
    missing = find_missing(payload)
    if missing:
        raise MissingDetails(missing)

    seller = payload["seller"]
    issued_at, iso = _iso_utc(payload["issued_at"])
    lines = [_line(i) for i in payload["items"]]

    def total(values) -> float:
        return round(sum(values), 5)

    header: dict[str, Any] = {
        "dateTimeIssued": iso,
        "receiptNumber": _text(payload["receipt_number"], 50),
        "uuid": "",
        "previousUUID": previous_uuid,
    }
    if replaces_uuid:
        header["referenceOldUUID"] = replaces_uuid
    receipt_type = "s"
    if payload.get("is_return"):
        if original_known:
            receipt_type = "r"
            header["referenceUUID"] = payload["original_uuid"]
        else:
            receipt_type = "RWR"
            header["documentUseReason"] = "B"  # sold before the pharmacy joined the e-Receipt system
            header["salesIssuedDateTime"] = _iso_utc(payload.get("original_issued_at") or payload["issued_at"])[1]
    header["currency"] = payload.get("currency") or "EGP"

    buyer: dict[str, Any] = {"type": "P"}
    total_amount = total(x["total"] for x in lines)
    if total_amount >= BUYER_ID_THRESHOLD:
        # Below this the authority does not ask who bought the medicine, so we do not tell.
        buyer.update(id=str(payload["buyer_national_id"]), name=_text(payload["buyer_name"], 100))

    document: dict[str, Any] = {
        "header": header,
        "documentType": {"receiptType": receipt_type, "typeVersion": "1.2"},
        "seller": {
            "rin": seller["rin"],
            "companyTradeName": _text(seller.get("name"), 200),
            "branchCode": _text(seller["branch_code"], 50),
            "branchAddress": {
                "country": "EG",
                "governate": _text(seller["governorate"], 100),
                "regionCity": _text(seller["city"], 100),
                "street": _text(seller["street"], 200),
                "buildingNumber": _text(seller["building"], 100),
                **({"postalCode": _text(seller["postal_code"], 30)} if seller.get("postal_code") else {}),
            },
            "deviceSerialNumber": _text(payload["device"]["serial"], 100),
            "activityCode": str(seller["activity_code"]),
        },
        "buyer": buyer,
        "itemData": lines,
        "totalSales": total(x["totalSale"] for x in lines),
        "totalCommercialDiscount": total(d["amount"] for x in lines for d in x.get("commercialDiscountData", [])),
        "netAmount": total(x["netSale"] for x in lines),
        "totalAmount": total_amount,
        "taxTotals": [{"taxType": "T1", "amount": total(x["taxableItems"][0]["amount"] for x in lines)}],
        "paymentMethod": payload.get("payment_method") or "O",
    }
    insurer_share = abs(float(payload.get("insurer_share") or 0))
    if insurer_share:
        document["contractor"] = {"name": _text(payload.get("insurer") or "Insurance", 100), "amount": round(insurer_share, 5)}
        document["beneficiary"] = {"amount": round(max(total_amount - insurer_share, 0.0), 5)}

    uuid = generate_eta_receipt_uuid(document)
    header["uuid"] = uuid
    return EtaReceipt(uuid, build_eta_qr_url(uuid, iso, total_amount, seller["rin"], preprod), issued_at, document)
