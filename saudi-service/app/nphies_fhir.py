"""NPHIES (CHI Saudi Arabia) HL7 FHIR R4 Builders for Eligibility, Prior Auth & Pharmacy Claims (INS-03, CMP-SA-04)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any


def build_nphies_eligibility_request(
    provider_license: str,
    insurer_id: str,
    patient_national_id: str,
    member_card_no: str,
    policy_number: str,
) -> dict[str, Any]:
    """Build an HL7 FHIR R4 CoverageEligibilityRequest Bundle for NPHIES."""
    req_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "resourceType": "Bundle",
        "id": str(uuid.uuid4()),
        "type": "message",
        "timestamp": now_iso,
        "entry": [
            {
                "resource": {
                    "resourceType": "MessageHeader",
                    "eventCoding": {
                        "system": "http://nphies.sa/terminology/CodeSystem/ksa-message-events",
                        "code": "eligibility-request",
                    },
                    "source": {"endpoint": f"http://provider.nphies.sa/{provider_license}"},
                }
            },
            {
                "resource": {
                    "resourceType": "CoverageEligibilityRequest",
                    "id": req_id,
                    "status": "active",
                    "purpose": ["benefits", "validation"],
                    "created": now_iso,
                    "patient": {"identifier": {"system": "http://nphies.sa/identifier/nationalid", "value": patient_national_id}},
                    "insurer": {"identifier": {"system": "http://nphies.sa/license/payer-license", "value": insurer_id}},
                    "insurance": [
                        {
                            "focal": True,
                            "coverage": {
                                "identifier": {"value": member_card_no},
                                "display": f"Policy {policy_number}",
                            },
                        }
                    ],
                }
            },
        ],
    }


def build_nphies_pharmacy_claim(
    provider_license: str,
    insurer_id: str,
    patient_national_id: str,
    member_card_no: str,
    claim_use: str,  # "preauthorization" | "claim"
    items: list[dict[str, Any]],
    prescription_ref: str = "",
) -> dict[str, Any]:
    """Build an HL7 FHIR R4 Pharmacy Claim / Pre-Authorization resource for NPHIES."""
    claim_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total_sar = round(sum(float(i.get("insurer_share", 0)) for i in items), 2)

    fhir_items = []
    for idx, line in enumerate(items, start=1):
        fhir_items.append(
            {
                "sequence": idx,
                "productOrService": {
                    "coding": [
                        {
                            "system": "http://nphies.sa/terminology/CodeSystem/medication-codes",
                            "code": str(line.get("sfda_code") or line.get("gtin") or line.get("item_code")),
                            "display": str(line.get("description", "")),
                        }
                    ]
                },
                "quantity": {"value": float(line.get("qty", 1))},
                "unitPrice": {"value": float(line.get("unit_price", 0)), "currency": "SAR"},
                "net": {"value": float(line.get("insurer_share", 0)), "currency": "SAR"},
            }
        )

    claim: dict[str, Any] = {
        "resourceType": "Claim",
        "id": claim_id,
        "status": "active",
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/claim-type",
                    "code": "pharmacy",
                }
            ]
        },
        "use": claim_use,
        "priority": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/processpriority",
                    "code": "normal",
                }
            ]
        },
        "created": now_iso,
        "provider": {"identifier": {"value": provider_license}},
        "insurer": {"identifier": {"value": insurer_id}},
        "patient": {"identifier": {"value": patient_national_id}},
        "insurance": [{"sequence": 1, "focal": True, "coverage": {"identifier": {"value": member_card_no}}}],
        "item": fhir_items,
        "total": {"value": total_sar, "currency": "SAR"},
    }
    if prescription_ref:
        claim["prescription"] = {"identifier": {"value": prescription_ref}}
    return claim


def build_nphies_payment_reconciliation(
    provider_license: str,
    insurer_id: str,
    payment_reference: str,
    claim_payments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build an HL7 FHIR R4 PaymentReconciliation resource for NPHIES remittance matching (INS-03)."""
    rec_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total_sar = round(sum(float(c.get("paid_amount", 0)) for c in claim_payments), 2)
    return {
        "resourceType": "PaymentReconciliation",
        "id": rec_id,
        "status": "active",
        "created": now_iso,
        "paymentIssuer": {"identifier": {"value": insurer_id}},
        "requestor": {"identifier": {"value": provider_license}},
        "outcome": "complete",
        "paymentDate": now_iso[:10],
        "paymentAmount": {"value": total_sar, "currency": "SAR"},
        "paymentIdentifier": {"value": payment_reference},
        "detail": [
            {
                "identifier": {"value": str(c.get("claim_id", ""))},
                "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/payment-type", "code": "payment"}]},
                "amount": {"value": float(c.get("paid_amount", 0)), "currency": "SAR"},
            }
            for c in claim_payments
        ],
    }
