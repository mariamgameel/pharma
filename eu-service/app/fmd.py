"""EU Falsified Medicines Directive (Delegated Regulation (EU) 2016/161) — securPharm Adapter (CMP-EU-01)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from typing import Any


@dataclass
class FmdCheckResult:
    gtin: str
    serial_no: str
    batch_no: str
    expiry_date: str
    status: str  # "decommissioned" | "queued_offline_art29" | "falsification_stop_art30"
    allow_dispense: bool
    notify_authority: bool
    message: str
    timestamp: str
    record: bool = True  # False: nothing happened to the pack, so nothing is saved

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def verify_and_decommission_pack(
    gtin: str,
    serial_no: str,
    batch_no: str,
    expiry_date: str,
    existing_pack_status: str | None = None,
    repository_online: bool = True,
    tamper_seal_broken: bool = False,
) -> FmdCheckResult:
    """
    Implement EU FMD rules:
    - Art. 25: Verify safety features and decommission unique identifier at supply.
    - Art. 29: If national repository is offline, buffer identifier for later decommissioning.
    - Art. 30: Suspected falsification (tampered or already dispensed) -> HARD STOP & notify authority.
    """
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if tamper_seal_broken or existing_pack_status in {"decommissioned", "falsification_stop_art30", "queued_offline_art29"}:
        reason = (
            "Anti-tampering device broken — suspected falsification (Art. 30). DO NOT SUPPLY."
            if tamper_seal_broken
            else f"Unique identifier {gtin}/{serial_no} already {existing_pack_status} — suspected falsification / duplicate supply (Art. 30). DO NOT SUPPLY."
        )
        return FmdCheckResult(
            gtin=gtin,
            serial_no=serial_no,
            batch_no=batch_no,
            expiry_date=expiry_date,
            status="falsification_stop_art30",
            allow_dispense=False,
            notify_authority=True,
            message=reason,
            timestamp=now_iso,
        )

    if date.fromisoformat(expiry_date) < datetime.now(timezone.utc).date():
        return FmdCheckResult(
            gtin=gtin,
            serial_no=serial_no,
            batch_no=batch_no,
            expiry_date=expiry_date,
            status="expired_stop",
            allow_dispense=False,
            notify_authority=False,
            message=f"This pack expired on {expiry_date}. DO NOT SUPPLY.",
            timestamp=now_iso,
            record=False,
        )

    if not repository_online:
        return FmdCheckResult(
            gtin=gtin,
            serial_no=serial_no,
            batch_no=batch_no,
            expiry_date=expiry_date,
            status="queued_offline_art29",
            allow_dispense=True,
            notify_authority=False,
            message="National repository offline — pack recorded in Art. 29 offline buffer for automatic decommissioning on reconnect.",
            timestamp=now_iso,
        )

    return FmdCheckResult(
        gtin=gtin,
        serial_no=serial_no,
        batch_no=batch_no,
        expiry_date=expiry_date,
        status="decommissioned",
        allow_dispense=True,
        notify_authority=False,
        message="Pack recorded as decommissioned (Art. 25). Test mode: securPharm itself is not connected.",
        timestamp=now_iso,
    )
