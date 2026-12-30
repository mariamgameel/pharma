"""Phase 3 Features: DDI Reference Aid (CAT-07), Rx Partial Fills (RX-07), EDA EPTTS (CMP-EG-04),
Distributor Ordering (PUR-07), 3rd-Party Courier Handoff (DEL-05), and Public API Webhooks (SRS §9).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from itertools import combinations
from typing import Any

# Reference-only interaction sample pairs (production uses a licensed database per CAT-07 / §5.4)
REFERENCE_DDI_MATRIX: dict[frozenset[str], dict[str, str]] = {
    frozenset({"warfarin", "aspirin"}): {
        "severity": "Major",
        "note": "Increased bleeding risk. Reference aid only — pharmacist clinical judgment required.",
    },
    frozenset({"warfarin", "ibuprofen"}): {
        "severity": "Major",
        "note": "NSAIDs increase anticoagulant bleeding risk. Reference aid only.",
    },
    frozenset({"sildenafil", "nitroglycerin"}): {
        "severity": "Contraindicated",
        "note": "Risk of severe hypotension. Reference aid only.",
    },
    frozenset({"ciprofloxacin", "calcium"}): {
        "severity": "Moderate",
        "note": "Reduced antibiotic absorption; separate administration times. Reference aid only.",
    },
}


def check_drug_interactions_reference(active_ingredients: list[str]) -> dict[str, Any]:
    """Check active ingredient pairs against reference interaction matrix (CAT-07, non-medical-device aid)."""
    normalized = sorted({i.strip().lower() for i in active_ingredients if i and i.strip()})
    warnings = []
    for a, b in combinations(normalized, 2):
        match = REFERENCE_DDI_MATRIX.get(frozenset({a, b}))
        if match:
            warnings.append({"ingredients": [a, b], **match})
    return {
        "disclaimer": "Reference aid for licensed pharmacists only; not a medical device diagnosis or treatment recommendation (SRS §5.4).",
        "interaction_count": len(warnings),
        "warnings": warnings,
    }


def apply_prescription_partial_fill(
    prescribed_qty: float,
    already_dispensed_qty: float,
    dispense_now_qty: float,
) -> dict[str, Any]:
    """Track partial fills & remaining owed quantities on a prescription line (RX-07)."""
    if dispense_now_qty <= 0:
        raise ValueError("dispense_now_qty must be positive.")
    new_dispensed = round(already_dispensed_qty + dispense_now_qty, 2)
    if new_dispensed > prescribed_qty + 0.001:
        raise ValueError(f"Cannot dispense {new_dispensed}; exceeds prescribed qty {prescribed_qty}.")
    owed_qty = round(max(0.0, prescribed_qty - new_dispensed), 2)
    status = "Filled" if owed_qty == 0 else "Partially Filled"
    return {
        "prescribed_qty": prescribed_qty,
        "dispensed_qty": new_dispensed,
        "owed_qty": owed_qty,
        "status": status,
    }


def build_eda_eptts_dispense_event(
    pharmacy_gln: str,
    gtin: str,
    serial_no: str,
    batch_no: str,
    expiry_date: str,
    receipt_uuid: str,
) -> dict[str, Any]:
    """Prepare Egypt EDA EPTTS pharmacy dispense message once pharmacy phase activates (CMP-EG-04)."""
    return {
        "standard": "GS1-EPCIS-2.0-EDA-EPTTS",
        "eventType": "ObjectEvent",
        "bizStep": "dispensing",
        "eventTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "readPoint": {"id": f"urn:epc:id:sgln:{pharmacy_gln}"},
        "epcList": [f"urn:epc:id:sgtin:{gtin}.{serial_no}"],
        "ilmd": {"lotNumber": batch_no, "itemExpirationDate": expiry_date},
        "etaReceiptUuid": receipt_uuid,
    }


def build_distributor_api_order(
    distributor_code: str,
    pharmacy_account_no: str,
    po_number: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Format an automated Purchase Order payload for large distributor APIs (PUR-07)."""
    return {
        "distributor": distributor_code,
        "accountNumber": pharmacy_account_no,
        "poNumber": po_number,
        "orderedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lines": [
            {
                "gtin": str(i.get("gtin", "")),
                "itemCode": str(i.get("item_code", "")),
                "qty": float(i.get("qty", 0)),
                "expectedBonusQty": float(i.get("bonus_qty", 0)),
            }
            for i in items
        ],
    }


def build_third_party_courier_shipment(
    courier_provider: str,  # e.g. "bosta_egypt"
    delivery_order_id: str,
    customer_name: str,
    customer_phone: str,
    address: str,
    cod_amount: float,
    requires_cold_chain: bool = False,
) -> dict[str, Any]:
    """Build 3rd-party courier handoff payload (e.g. Bosta Egypt) (DEL-05)."""
    return {
        "provider": courier_provider,
        "businessReference": delivery_order_id,
        "type": 10,  # Package delivery
        "cod": round(max(0.0, cod_amount), 2),
        "receiver": {"fullName": customer_name, "phone": customer_phone},
        "dropOffAddress": {"firstLine": address},
        "specs": {
            "packageDetails": {
                "description": "Cold-Chain Pharmacy Order (2-8C)" if requires_cold_chain else "Pharmacy Order",
                "fragile": True,
                "coldChain": requires_cold_chain,
            }
        },
    }


def sign_webhook_payload(secret: str, event_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Sign a Public API webhook event with HMAC-SHA256 for chain & partner integrations (SRS §9)."""
    body_dict = {
        "event": event_name,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data": payload,
    }
    raw_body = json.dumps(body_dict, sort_keys=True, separators=(",", ":"))
    sig = hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "headers": {
            "Content-Type": "application/json",
            "X-Nexus-Event": event_name,
            "X-Nexus-Signature": f"sha256={sig}",
        },
        "body": raw_body,
    }


def verify_webhook_signature(secret: str, raw_body: str, signature_header: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


# None of these is open to outside calls: they build messages for the server's own code, and signing one needs a secret.
