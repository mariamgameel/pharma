"""German Cash Register Security (KassenSichV) Cloud TSE Signing Adapter (CMP-EU-03)."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any


def sign_kassensichv_transaction(
    tse_serial_number: str,
    signature_counter: int,
    transaction_number: int,
    process_type: str,  # "Kassenbeleg-V1"
    gross_19_eur: float,
    gross_7_eur: float,
    gross_0_eur: float,
    cash_eur: float,
    non_cash_eur: float,
    tse_signing_secret: str,
) -> dict[str, Any]:
    """Produce a KassenSichV-structured Cloud TSE signature record for German POS receipts."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    process_data = (
        f"Beleg^{gross_19_eur:.2f}_{gross_7_eur:.2f}_{gross_0_eur:.2f}_0.00_0.00^"
        f"{cash_eur:.2f}:Bar_{non_cash_eur:.2f}:Unbar"
    )
    payload_to_sign = f"{tse_serial_number}|{transaction_number}|{signature_counter}|{process_type}|{process_data}|{now_iso}"
    sig_raw = hmac.new(tse_signing_secret.encode("utf-8"), payload_to_sign.encode("utf-8"), hashlib.sha256).digest()
    signature_b64 = base64.b64encode(sig_raw).decode("ascii")

    return {
        "tse_serial_number": tse_serial_number,
        "transaction_number": transaction_number,
        "signature_counter": signature_counter,
        "start_time": now_iso,
        "end_time": now_iso,
        "process_type": process_type,
        "process_data": process_data,
        "signature_algorithm": "hmac-sha256-sandbox",  # a certified TSE signs with ECDSA; none is connected
        "mode": "sandbox",
        "signature_value": signature_b64,
    }
