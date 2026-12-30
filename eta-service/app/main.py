"""Egypt ETA e-Receipt service (CMP-EG-01). The back office sends plain sales; this builds, submits and tracks them."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.eta_client import EtaHttpClient, EtaUnavailable, ReceiptRejected
from app.eta_core import (
    CORRECTION_HOURS,
    SUBMISSION_HOURS,
    MissingDetails,
    build_eta_receipt_document,
    check_24h_submission_window,
)
from app.storage import ACCEPTED, ChainMoved, EtaStorage

app = FastAPI(title="Nexus PharmaOS - Egypt ETA e-Receipt Service", version="0.4.0")
storage = EtaStorage()
eta_client = EtaHttpClient()


def verify_service_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    """Fail-closed service-to-service API key verification using constant-time comparison."""
    required = os.getenv("NEXUS_SERVICE_API_KEY", "").strip()
    if not required:
        if os.getenv("NEXUS_ALLOW_UNAUTHENTICATED_DEV") == "1":
            return
        raise HTTPException(
            status_code=503,
            detail="NEXUS_SERVICE_API_KEY is not configured; service is failing closed.",
        )
    if not hmac.compare_digest((x_api_key or "").encode(), required.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing X-API-Key.")


Tenant = Annotated[str, Field(min_length=1, max_length=140)]
Amount = Annotated[float, Field(allow_inf_nan=False, ge=0, le=1_000_000_000)]


class Device(BaseModel):
    """The till as registered with ETA. The secrets are used to sign in and never stored here."""

    code: str = "DEFAULT-POS"
    serial: str = ""
    os_version: str = "Windows 11"
    client_id: str = ""
    client_secret: str = ""
    preshared_key: str = ""


class ReceiptSubmissionRequest(BaseModel):
    tenant_id: Tenant
    receipt_number: str
    issued_at: str
    currency: str = "EGP"
    is_return: bool = False
    original_uuid: str = ""
    original_issued_at: str = ""
    total_amount: Amount  # for the caller only: the receipt's total is worked out from its lines
    payment_method: str = "O"
    insurer: str = ""
    insurer_share: Amount = 0.0
    buyer_name: str = ""
    buyer_national_id: str = ""
    seller: dict[str, Any] = Field(default_factory=dict)
    device: Device = Field(default_factory=Device)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)


class ReceiptCheckRequest(BaseModel):
    tenant_id: Tenant
    receipt_number: str
    device: Device = Field(default_factory=Device)


def refuse(code: str, message: str, **extra) -> HTTPException:
    """422: the receipt itself needs attention. A 502 means only the connection does."""
    return HTTPException(status_code=422, detail={"code": code, "message": message, **extra})


@app.get("/health")
def health():
    return {"status": "ok", "service": "eta-service", "mode": eta_client.mode}


@app.get("/api/v1/eta/status", dependencies=[Depends(verify_service_api_key)])
def eta_status(tenant_id: Tenant):
    return {"status": "ok", "mode": eta_client.mode, **storage.get_health_summary(tenant_id=tenant_id)}


def _answer(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "uuid": row["uuid"],
        "previous_uuid": row["previous_uuid"],
        "qr_url": row["qr_url"],
        "status": row["status"],
        "eta_document": json.loads(row["eta_document_json"]),
    }


@app.post("/api/v1/eta/receipts/submit", dependencies=[Depends(verify_service_api_key)])
def submit_receipt(req: ReceiptSubmissionRequest):
    """Report one receipt. Safe to call again: a receipt already taken in is never sent twice."""
    mode = eta_client.mode
    # One at a time: each receipt carries the UUID of the one before it.
    with storage._lock:
        known = storage.latest(req.receipt_number, req.tenant_id, mode)
        if known and known["status"] in ACCEPTED:
            return _answer(known)

        previous = known["previous_uuid"] if known else storage.get_last_uuid(req.device.code, req.tenant_id, mode)
        replaces = json.loads(known["eta_document_json"])["header"].get("referenceOldUUID", "") if known else ""
        corrects = ""
        original_known = storage.knows(req.original_uuid, req.tenant_id, mode)

        def build(replaces_uuid: str):
            return build_eta_receipt_document(
                req.model_dump(), previous, preprod=mode != "live", replaces_uuid=replaces_uuid, original_known=original_known
            )

        try:
            receipt = build(replaces)
            if known and receipt.uuid != known["uuid"]:
                # Something was corrected since the last try. The new version must name the one it replaces.
                receipt = build(known["uuid"])
                replaces = corrects = known["uuid"]
                known = None
        except MissingDetails as exc:
            raise refuse("missing_details", str(exc), missing=exc.missing)
        except ValueError as exc:
            raise refuse("invalid_values", str(exc))

        in_time, age = check_24h_submission_window(receipt.issued_at, limit_hours=CORRECTION_HOURS if replaces else SUBMISSION_HOURS)
        if not in_time:
            if age < -0.083:
                raise refuse("future_dated", f"Receipt issued_at is {abs(age):.2f} hours in the future.")
            raise refuse("too_late", f"The sale was {age:.0f} hours ago. ETA no longer accepts it without a Late Submission Request.")

        if not known:
            try:
                storage.add(
                    receipt.uuid, req.receipt_number, req.device.code, previous, receipt.qr_url, receipt.document, req.tenant_id, mode,
                    replaces=corrects,
                )
            except ChainMoved as exc:
                raise HTTPException(status_code=503, detail={"code": "unavailable", "message": "This till is reporting another receipt. Try again."}) from exc
        try:
            result = eta_client.submit(receipt.document, req.device.model_dump(), sent_before=bool(known), tenant_id=req.tenant_id)
        except ReceiptRejected as exc:
            storage.set_status(receipt.uuid, "rejected", str(exc), attempt=True, tenant_id=req.tenant_id)
            raise refuse("rejected", f"ETA refused the receipt: {exc}")
        except EtaUnavailable as exc:
            storage.set_status(receipt.uuid, "retry", str(exc), attempt=True, tenant_id=req.tenant_id)
            raise HTTPException(status_code=502, detail={"code": "unavailable", "message": str(exc)})
        storage.set_status(receipt.uuid, result["status"], submission_uuid=result["submission_uuid"], attempt=True, tenant_id=req.tenant_id)
        # pyrefly: ignore[bad-argument-type]
        return _answer(storage.latest(req.receipt_number, req.tenant_id, mode))


class B2BInvoiceRequest(BaseModel):
    tenant_id: Tenant
    invoice_number: str
    document_type: str = "I"  # I = Invoice, C = Credit Note, D = Debit Note
    issued_at: str
    currency: str = "EGP"
    issuer_rin: str
    issuer_name: str
    receiver_rin: str
    receiver_name: str
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)


@app.post("/api/v1/eta/invoices/submit", dependencies=[Depends(verify_service_api_key)])
def submit_b2b_einvoice(req: B2BInvoiceRequest):
    """Build and submit an Egypt ETA B2B e-Invoice v1.0 document (CMP-EG-03)."""
    if req.document_type not in ("I", "C", "D"):
        raise HTTPException(status_code=422, detail="document_type must be I, C, or D.")
    if not req.issuer_rin.strip() or not req.receiver_rin.strip():
        raise HTTPException(status_code=422, detail="Both issuer_rin and receiver_rin are required for ETA B2B e-Invoice.")
    if not req.items:
        raise HTTPException(status_code=422, detail="At least one invoice line item is required.")

    try:
        issued = datetime.fromisoformat(req.issued_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="issued_at is not a valid date and time.") from exc
    if (issued if issued.tzinfo else issued.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="issued_at is in the future.")

    invoice_lines = []
    net_total = 0.0
    tax_total = 0.0
    for idx, line in enumerate(req.items, start=1):
        try:
            qty = float(line.get("qty", 1))
            unit_price = float(line.get("unit_price", 0))
            vat_rate = float(line.get("vat_rate", 0))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Line {idx}: invalid numeric value.") from exc
        if not all(map(math.isfinite, (qty, unit_price, vat_rate))) or qty <= 0 or unit_price < 0 or not 0 <= vat_rate <= 1:
            raise HTTPException(
                status_code=422,
                detail=f"Line {idx}: qty must be > 0, unit_price >= 0, and vat_rate between 0 and 1 (0.14 is 14%).",
            )
        net = round(qty * unit_price, 5)
        vat = round(net * vat_rate, 5)
        net_total += net
        tax_total += vat
        invoice_lines.append(
            {
                "description": str(line.get("description") or line.get("item_code") or f"Line {idx}"),
                "itemType": "EGS" if str(line.get("item_code", "")).startswith("EG-") else "GS1",
                "itemCode": str(line.get("item_code") or ""),
                "unitType": "EA",
                "quantity": qty,
                "unitValue": {"currencySold": req.currency, "amountEGP": unit_price},
                "salesTotal": net,
                "netTotal": net,
                "total": round(net + vat, 5),
                "taxableItems": [{"taxType": "T1", "amount": vat, "subType": "V009" if vat_rate > 0 else "V001", "rate": round(vat_rate * 100, 2)}],
            }
        )

    doc = {
        "issuer": {"type": "B", "id": req.issuer_rin.strip(), "name": req.issuer_name},
        "receiver": {"type": "B", "id": req.receiver_rin.strip(), "name": req.receiver_name},
        "documentType": req.document_type,
        "documentTypeVersion": "1.0",
        "dateTimeIssued": req.issued_at,
        "internalID": req.invoice_number,
        "invoiceLines": invoice_lines,
        "totalSalesAmount": round(net_total, 5),
        "netAmount": round(net_total, 5),
        "totalAmount": round(net_total + tax_total, 5),
        "taxTotals": [{"taxType": "T1", "amount": round(tax_total, 5)}],
    }
    doc_uuid = hashlib.sha256(json.dumps(doc, sort_keys=True).encode("utf-8")).hexdigest()
    status = "accepted_sandbox" if eta_client.mode == "sandbox" else "queued_for_signature"
    try:
        storage.save_b2b_invoice(
            uuid=doc_uuid,
            tenant_id=req.tenant_id,
            invoice_number=req.invoice_number,
            document_type=req.document_type,
            mode=eta_client.mode,
            status=status,
            document=doc,
        )
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail=f"B2B invoice '{req.invoice_number}' already exists for tenant '{req.tenant_id}'.",
        )
    return {
        "uuid": doc_uuid,
        "status": status,
        "mode": eta_client.mode,
        "eta_einvoice_document": doc,
    }


@app.post("/api/v1/eta/receipts/check", dependencies=[Depends(verify_service_api_key)])
def check_receipt(req: ReceiptCheckRequest):
    """ETA takes a receipt in first and validates it afterwards. This asks for the final result."""
    row = storage.latest(req.receipt_number, req.tenant_id, eta_client.mode)
    if not row:
        raise HTTPException(status_code=404, detail="This receipt was not submitted in the current mode.")
    if row["status"] != "accepted":
        return {"result": {"valid": "valid", "accepted_sandbox": "valid", "invalid": "invalid"}.get(row["status"], "checking"),
                "errors": row["error_message"]}
    try:
        result, errors = eta_client.check(row["uuid"], row["submission_uuid"], req.device.model_dump(), tenant_id=req.tenant_id)
    except EtaUnavailable as exc:
        raise HTTPException(status_code=502, detail={"code": "unavailable", "message": str(exc)})
    if result != "checking":
        storage.set_status(row["uuid"], result, errors, tenant_id=req.tenant_id)
    return {"result": result, "errors": errors}


class EdaEpttsEventRequest(BaseModel):
    tenant_id: Tenant
    pharmacy_gln: str
    event_type: str  # receive, dispense, return
    packs: list[dict[str, Any]] = Field(default_factory=list)


@app.post("/api/v1/eda/eptts/events", dependencies=[Depends(verify_service_api_key)])
def submit_eda_eptts_event(req: EdaEpttsEventRequest):
    """Egypt EDA EPTTS track-and-trace adapter for serialized DataMatrix packs (CMP-EG-04)."""
    if req.event_type not in ("receive", "dispense", "return"):
        raise HTTPException(status_code=422, detail="event_type must be receive, dispense, or return.")
    if not req.packs:
        raise HTTPException(status_code=422, detail="At least one serialized pack is required.")
    if eta_client.mode != "sandbox":  # nothing is sent yet, so it must not look as if it was
        raise HTTPException(status_code=503, detail="Reporting to EDA EPTTS is not built yet; it only answers in test mode.")
    return {
        "status": "accepted_sandbox",
        "authority": "EDA_EPTTS",
        "tenant_id": req.tenant_id,
        "pharmacy_gln": req.pharmacy_gln,
        "event_type": req.event_type,
        "pack_count": len(req.packs),
    }


@app.post("/api/v1/eta/receipts/retry", dependencies=[Depends(verify_service_api_key)])
def retry_queued_receipts(tenant_id: Tenant):
    """Flush retry-status ETA e-Receipts within the 24-hour legal submission window (CMP-EG-01)."""
    mode = eta_client.mode
    pending = storage.list_retry_receipts(tenant_id=tenant_id, mode=mode)
    retried = 0
    succeeded = 0
    expired = 0
    rejected = 0
    still_pending = 0

    for row in pending:
        retried += 1
        doc = json.loads(row["eta_document_json"])
        header = doc.get("header") or {}
        raw_ts = str(header.get("dateTimeIssued") or "")
        replaces = bool(header.get("referenceOldUUID"))
        try:
            issued_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if issued_dt.tzinfo is None:
                issued_dt = issued_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            storage.set_status(row["uuid"], "expired", "Invalid dateTimeIssued in stored receipt.", attempt=True, tenant_id=tenant_id)
            expired += 1
            continue

        in_time, _age = check_24h_submission_window(
            issued_dt,
            limit_hours=CORRECTION_HOURS if replaces else SUBMISSION_HOURS,
        )
        if not in_time:
            storage.set_status(
                row["uuid"],
                "expired",
                "Exceeded legal ETA submission window during retry.",
                attempt=True,
                tenant_id=tenant_id,
            )
            expired += 1
            continue

        device = {
            "code": row["pos_device"],
            "serial": (doc.get("seller") or {}).get("deviceSerialNumber") or "",
        }
        try:
            result = eta_client.submit(doc, device, sent_before=row["attempts"] > 0, tenant_id=tenant_id)
        except ReceiptRejected as exc:
            storage.set_status(row["uuid"], "rejected", str(exc), attempt=True, tenant_id=tenant_id)
            rejected += 1
        except EtaUnavailable as exc:
            storage.set_status(row["uuid"], "retry", str(exc), attempt=True, tenant_id=tenant_id)
            still_pending += 1
        else:
            storage.set_status(
                row["uuid"],
                result["status"],
                submission_uuid=result["submission_uuid"],
                attempt=True,
                tenant_id=tenant_id,
            )
            succeeded += 1

    return {
        "tenant_id": tenant_id,
        "mode": mode,
        "status": "retry_sweep_completed",
        "checked": retried,
        "succeeded": succeeded,
        "expired": expired,
        "rejected": rejected,
        "still_pending": still_pending,
    }
