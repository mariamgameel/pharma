"""FastAPI entrypoint for Saudi Compliance Microservice: ZATCA Phase 2, SFDA RSD, and NPHIES FHIR R4 (Auth + Tenant-Scoped)."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from app.nphies_fhir import (
    build_nphies_eligibility_request,
    build_nphies_payment_reconciliation,
    build_nphies_pharmacy_claim,
)
from app.sfda_rsd import build_rsd_event_message, evaluate_shortage_notice_compliance
from app.security import verify_service_api_key
from app.storage import InvoiceConflict, SaudiStorage
from app.zatca import generate_zatca_csr, is_saudi_vat_number, issue_csid_onboarding, process_zatca_phase2_invoice

app = FastAPI(title="Nexus PharmaOS - Saudi Arabia Compliance Service", version="0.3.0")
storage = SaudiStorage()


Money = Annotated[float, Field(allow_inf_nan=False, ge=0, le=100_000_000)]
Tenant = Annotated[str, Field(min_length=1, max_length=140)]
Text = Annotated[str, Field(min_length=1, max_length=200)]


def require_sandbox() -> None:
    """Only test mode exists: the signatures and answers here are made up. Refuse rather than let them pass as real."""
    if os.getenv("SAUDI_MODE", "sandbox").strip().lower() != "sandbox":
        raise HTTPException(status_code=503, detail="Live ZATCA, SFDA and NPHIES connections are not built yet. Set SAUDI_MODE=sandbox.")


SERVICE = [Depends(verify_service_api_key), Depends(require_sandbox)]


def content_hash(req: BaseModel) -> str:
    return hashlib.sha256(json.dumps(req.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


class ZatcaInvoiceRequest(BaseModel):
    tenant_id: Tenant
    invoice_number: Text
    branch_code: str = Field(default="KSA-RIYADH-01", min_length=1, max_length=140)
    issued_at: str | None = None
    is_b2b: bool = False
    is_credit_note: bool = False
    original_invoice: str = Field(default="", max_length=200)
    seller_name: Text
    seller_vat_no: str = Field(default="", max_length=20)
    buyer_name: str = Field(default="Walk-in Patient", max_length=200)
    currency: str = Field(default="SAR", pattern=r"^[A-Z]{3}$")
    net_total: Money
    vat_total: Money = 0.0
    grand_total: Money
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def _totals_match(self):
        if abs(self.net_total + self.vat_total - self.grand_total) > 0.02:
            raise ValueError("net_total and vat_total do not add up to grand_total.")
        if self.items and not abs(sum(float(i.get("line_total") or 0) for i in self.items) - self.net_total) <= 0.01 * len(self.items) + 0.01:
            raise ValueError("The lines do not add up to net_total.")
        if self.is_credit_note and not self.original_invoice:
            raise ValueError("A credit note needs the invoice it corrects.")
        return self


class RsdEventRequest(BaseModel):
    tenant_id: Tenant
    event_type: str  # accept | dispense | return | transfer
    pharmacy_gln: str = ""
    packs: list[dict[str, Any]]
    prescription_id: str | None = None
    counterparty_gln: str | None = None


class ShortageNoticeRequest(BaseModel):
    tenant_id: Tenant
    item_code: str
    sfda_code: str
    expected_interruption_date: str  # YYYY-MM-DD
    reason: str


class NphiesEligibilityPayload(BaseModel):
    tenant_id: Tenant
    provider_license: str
    insurer_id: str
    patient_national_id: str
    member_card_no: str
    policy_number: str


class NphiesClaimPayload(BaseModel):
    tenant_id: Tenant
    provider_license: str
    insurer_id: str
    patient_national_id: str
    member_card_no: str
    claim_use: Literal["claim", "preauthorization"] = "claim"
    claim_ref: str | None = Field(default=None, max_length=140)  # our claim, so sending it again is not a second claim
    prescription_ref: str = ""
    items: list[dict[str, Any]] = Field(default_factory=list)


def _missing(message: str) -> HTTPException:
    """The ERP waits for these to be filled in instead of giving up."""
    return HTTPException(status_code=422, detail={"code": "missing_details", "message": message})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/saudi/status", dependencies=SERVICE)
def status(tenant_id: Annotated[str, Query(min_length=1)]):
    return {"status": "ok", "country_pack": "Saudi Arabia", **storage.get_reconciliation_summary(tenant_id=tenant_id)}


@app.post("/api/v1/zatca/invoices/submit", dependencies=SERVICE)
def submit_zatca_invoice(req: ZatcaInvoiceRequest):
    if not is_saudi_vat_number(req.seller_vat_no):
        raise _missing("Fill in the company's Saudi VAT number: 15 digits, starting and ending with 3.")

    def build(icv: int, previous_hash: str) -> dict[str, Any]:
        result = process_zatca_phase2_invoice(req.model_dump(), icv=icv, previous_invoice_hash=previous_hash)
        if not req.is_b2b and not result.within_24h_window:
            raise HTTPException(
                status_code=422,
                detail={"code": "too_late", "message": "Simplified B2C invoice exceeded ZATCA 24-hour reporting window."},
            )
        return {
            "invoice_uuid": result.invoice_uuid,
            "icv": result.icv,
            "invoice_hash_b64": result.invoice_hash_b64,
            "previous_invoice_hash": result.previous_invoice_hash,
            "qr_code_b64": result.qr_code_b64,
            "status": result.clearance_or_reporting_status,
            "ubl_xml": result.ubl_xml,
        }

    try:
        row = storage.add_zatca_invoice(req.tenant_id, req.branch_code, req.invoice_number, content_hash(req), build)
    except InvoiceConflict as exc:
        raise HTTPException(status_code=409, detail={"code": "rejected", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "rejected", "message": str(exc)}) from exc
    return {
        "uuid": row["invoice_uuid"],
        **{k: row[k] for k in ("icv", "invoice_hash_b64", "previous_invoice_hash", "qr_code_b64", "status", "ubl_xml")},
    }


@app.post("/api/v1/sfda/rsd/events", dependencies=SERVICE)
@app.post("/api/v1/rsd/events", dependencies=SERVICE)
def submit_rsd_event(req: RsdEventRequest):
    if not req.pharmacy_gln.strip():
        raise _missing("Fill in the company's Pharmacy License No.")
    try:
        msg = build_rsd_event_message(
            event_type=req.event_type,
            gln=req.pharmacy_gln,
            packs=req.packs,
            prescription_id=req.prescription_id,
            counterparty_gln=req.counterparty_gln,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    storage.save_rsd_event(msg, status="accepted_sandbox", tenant_id=req.tenant_id)
    return {"status": "accepted_sandbox", "message": msg}


@app.post("/api/v1/sfda/shortage-notices", dependencies=SERVICE)
def record_shortage_notice(req: ShortageNoticeRequest):
    try:
        expected_dt = date.fromisoformat(req.expected_interruption_date)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid expected_interruption_date; use YYYY-MM-DD.")

    check = evaluate_shortage_notice_compliance(expected_dt)
    storage.save_shortage_notice(
        item_code=req.item_code,
        sfda_code=req.sfda_code,
        expected_date=req.expected_interruption_date,
        lead_days=check["lead_days"],
        compliant=check["meets_sfda_6_month_rule"],
        reason=req.reason,
        tenant_id=req.tenant_id,
    )
    return {"recorded": True, **check}


@app.post("/api/v1/nphies/eligibility", dependencies=SERVICE)
def nphies_eligibility(req: NphiesEligibilityPayload):
    data = req.model_dump(exclude={"tenant_id"})
    bundle = build_nphies_eligibility_request(**data)
    # Nobody was asked, so nobody is "eligible".
    return {"status": "not_checked_sandbox", "eligible": None, "fhir_bundle": bundle}


class ZatcaCsrRequest(BaseModel):
    org_name: str
    vat_no: str
    branch_name: str
    serial_number: str
    environment: str = "sandbox"


class ZatcaCsidRequest(BaseModel):
    csr_base64: str
    otp: str = ""
    stage: str = "compliance"


class NphiesReconcilePayload(BaseModel):
    tenant_id: Tenant
    provider_license: str
    insurer_id: str
    payment_reference: str
    claim_payments: list[dict[str, Any]] = Field(default_factory=list)


@app.post("/api/v1/zatca/onboarding/csr", dependencies=SERVICE)
def zatca_generate_csr(req: ZatcaCsrRequest):
    try:
        return generate_zatca_csr(
            org_name=req.org_name,
            vat_no=req.vat_no,
            branch_name=req.branch_name,
            serial_number=req.serial_number,
            environment=req.environment,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/v1/zatca/onboarding/csid", dependencies=SERVICE)
def zatca_issue_csid(req: ZatcaCsidRequest):
    try:
        return issue_csid_onboarding(csr_base64=req.csr_base64, otp=req.otp, stage=req.stage)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/v1/nphies/reconcile", dependencies=SERVICE)
def nphies_reconcile(req: NphiesReconcilePayload):
    rec = build_nphies_payment_reconciliation(
        provider_license=req.provider_license,
        insurer_id=req.insurer_id,
        payment_reference=req.payment_reference,
        claim_payments=req.claim_payments,
    )
    return {"status": "reconciled_sandbox", "fhir_payment_reconciliation": rec}


@app.post("/api/v1/nphies/claims", dependencies=SERVICE)
def nphies_claim(req: NphiesClaimPayload):
    missing = [
        label
        for label, value in (
            ("the Pharmacy License No", req.provider_license), ("the patient's national ID", req.patient_national_id),
            ("the member card number", req.member_card_no), ("the items", req.items),
        )
        if not value
    ]
    if missing:
        raise _missing(f"The claim needs {', '.join(missing)}.")
    claim = build_nphies_pharmacy_claim(**req.model_dump(exclude={"tenant_id", "claim_ref"}))
    try:
        claim_id, claim_state = storage.add_nphies_claim(
            req.tenant_id, req.claim_ref, content_hash(req), req.insurer_id, "received_sandbox", claim
        )
    except InvoiceConflict as exc:
        raise HTTPException(status_code=409, detail={"code": "rejected", "message": str(exc)}) from exc
    # No insurer has seen it, so there is no approval and no approval number.
    return {"status": claim_state, "claim_id": claim_id, "approval_no": None, "fhir_claim": {**claim, "id": claim_id}}


@app.get("/api/v1/nphies/claims/{claim_id}/status", dependencies=SERVICE)
def nphies_claim_status(claim_id: str, tenant_id: Annotated[str, Query(min_length=1)]):
    """What is known here about a claim (INS-03, CMP-SA-04)."""
    state = storage.claim_status(tenant_id, claim_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Claim not found.")
    return {"claim_id": claim_id, "tenant_id": tenant_id, "status": state, "outcome": "queued"}


@app.get("/api/v1/sfda/rsd/reconciliation", dependencies=SERVICE)
def sfda_rsd_reconciliation(tenant_id: Annotated[str, Query(min_length=1)]):
    """SFDA RSD events recorded here (CMP-SA-02). Nothing is compared with SFDA in test mode."""
    return {
        "tenant_id": tenant_id,
        "total_rsd_events": storage.get_reconciliation_summary(tenant_id)["rsd_events"],
        "reconciled": False,
        "mode": "sandbox",
    }


@app.get("/api/v1/sfda/shortage-notices", dependencies=SERVICE)
def list_shortage_notices(tenant_id: Annotated[str, Query(min_length=1)]):
    """List recorded SFDA 6-month supply shortage notices (CMP-SA-03)."""
    return {"tenant_id": tenant_id, "notices": storage.shortage_notices(tenant_id)}
