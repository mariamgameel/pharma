"""SFDA Drug Track & Trace (RSD) Message Builders & 6-Month Shortage Notification (CMP-SA-02, CMP-SA-03)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

VALID_RSD_EVENTS = {"accept", "dispense", "return", "transfer"}


def build_rsd_event_message(
    event_type: str,
    gln: str,
    packs: list[dict[str, Any]],
    prescription_id: str | None = None,
    counterparty_gln: str | None = None,
) -> dict[str, Any]:
    """Build an SFDA RSD pack-level track-and-trace notification payload (GTIN + Serial + Batch + Expiry)."""
    normalized = event_type.lower().strip()
    if normalized not in VALID_RSD_EVENTS:
        raise ValueError(f"Unsupported SFDA RSD event '{event_type}'. Must be one of {sorted(VALID_RSD_EVENTS)}.")
    if not packs:
        raise ValueError("At least one serialized pack (GTIN + serial_no) is required for RSD reporting.")

    validated_packs = []
    for p in packs:
        gtin = str(p.get("gtin", "")).strip()
        serial = str(p.get("serial_no", "")).strip()
        if not gtin or not serial:
            raise ValueError("Every RSD pack must include both 'gtin' and 'serial_no'.")
        validated_packs.append(
            {
                "GTIN": gtin,
                "SN": serial,
                "BN": str(p.get("batch_no", "")),
                "XD": str(p.get("expiry_date", "")),
            }
        )

    return {
        "messageId": f"RSD-{uuid.uuid4().hex[:12].upper()}",
        "eventType": normalized.upper(),
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pharmacyGLN": gln,
        "counterpartyGLN": counterparty_gln,
        "prescriptionId": prescription_id,
        "productList": validated_packs,
    }


def evaluate_shortage_notice_compliance(expected_interruption_date: date, notice_date: date | None = None) -> dict[str, Any]:
    """Verify SFDA 6-month (180-day) advance shortage notification rule (CMP-SA-03)."""
    ref = notice_date or date.today()
    lead_days = (expected_interruption_date - ref).days
    return {
        "notice_date": ref.isoformat(),
        "expected_interruption_date": expected_interruption_date.isoformat(),
        "lead_days": lead_days,
        "meets_sfda_6_month_rule": lead_days >= 180,
    }
