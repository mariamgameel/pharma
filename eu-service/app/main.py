"""FastAPI entrypoint for EU / Germany Compliance Service: FMD, KassenSichV TSE, XRechnung & DATEV (Auth + Tenant-Scoped)."""

from __future__ import annotations

import base64
import binascii
import os
from datetime import date
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from .fmd import verify_and_decommission_pack
from .security import parse_xml, verify_service_api_key
from .storage import ArchiveConflict, EuStorage
from .tse import sign_kassensichv_transaction
from .xrechnung import (
    build_xrechnung_en16931_xml,
    build_zugferd_en16931,
    export_datev_buchungsstapel_csv,
    parse_incoming_zugferd_xml,
    parse_incoming_xrechnung_xml,
)

app = FastAPI(title="Nexus PharmaOS - EU/Germany Compliance Service", version="0.4.0")
storage = EuStorage()


Money = Annotated[float, Field(allow_inf_nan=False, ge=-10_000_000, le=10_000_000)]
Tenant = Annotated[str, Field(min_length=1, max_length=140)]
# The number ends up in file names, XML and PDF, so it holds nothing with a meaning there.
InvoiceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._/\-]{0,99}$")]


class FmdDecommissionRequest(BaseModel):
    tenant_id: Tenant
    transaction_ref: str = Field(default="", max_length=140)  # the sale, so sending it again is not a second supply
    gtin: str = Field(min_length=1, max_length=20)
    serial_no: str = Field(min_length=1, max_length=40)
    batch_no: str = Field(max_length=40)
    expiry_date: date
    repository_online: bool = True
    tamper_seal_broken: bool = False


class TseSignRequest(BaseModel):
    tenant_id: Tenant
    transaction_ref: str = Field(default="", max_length=140)  # the receipt, so sending it again gives the same signature
    tse_serial_number: str = Field(default="TSE-DE-BERLIN-01", min_length=1, max_length=80, pattern=r"^[^|^]+$")
    gross_19_eur: Money = 0.0
    gross_7_eur: Money = 0.0
    gross_0_eur: Money = 0.0
    cash_eur: Money = 0.0
    non_cash_eur: Money = 0.0

    @model_validator(mode="after")
    def _payments_match(self):
        if abs(self.gross_19_eur + self.gross_7_eur + self.gross_0_eur - self.cash_eur - self.non_cash_eur) > 0.011:
            raise ValueError("The payments do not add up to the receipt total.")
        return self


class XmlDocument(BaseModel):
    tenant_id: Tenant
    xml: str = Field(default="", max_length=5_000_000)
    pdf_base64: str = Field(default="", max_length=15_000_000)


class DatevRequest(BaseModel):
    entries: list[dict[str, Any]] = Field(default_factory=list, max_length=50_000)


class XRechnungRequest(BaseModel):
    tenant_id: Tenant
    invoice_id: InvoiceId
    issue_date: date
    seller_name: str
    seller_vat_id: str
    buyer_name: str
    buyer_leitweg_id: str
    net_total: Money
    vat_rate_pct: float = Field(default=19.0, ge=0, le=100, allow_inf_nan=False)
    iban: str = Field(default="", max_length=34)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def _lines_match(self):
        if self.items and not abs(sum(float(i.get("line_total") or 0) for i in self.items) - self.net_total) <= 0.01 * len(self.items):
            raise ValueError("The lines do not add up to net_total.")
        return self


def _archive(invoice_id: str, xml: str, direction: str, tenant_id: str, party: str = "") -> None:
    try:
        storage.archive_xrechnung(invoice_id, xml, direction=direction, tenant_id=tenant_id, party=party)
    except ArchiveConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/eu/status", dependencies=[Depends(verify_service_api_key)])
def status(tenant_id: Annotated[str, Query(min_length=1)]):
    return {"status": "ok", "country_pack": "Germany (EU)", **storage.summary(tenant_id=tenant_id)}


@app.post("/api/v1/eu/fmd/decommission", dependencies=[Depends(verify_service_api_key)])
def fmd_decommission(req: FmdDecommissionRequest):
    data = storage.record_pack(
        req.gtin,
        req.serial_no,
        req.tenant_id,
        req.transaction_ref,
        lambda existing: verify_and_decommission_pack(
            gtin=req.gtin,
            serial_no=req.serial_no,
            batch_no=req.batch_no,
            expiry_date=req.expiry_date.isoformat(),
            existing_pack_status=existing,
            repository_online=req.repository_online,
            tamper_seal_broken=req.tamper_seal_broken,
        ).to_dict(),
    )
    data = {k: v for k, v in data.items() if k != "record"}
    if not data["allow_dispense"]:
        raise HTTPException(status_code=409, detail=data)
    return data


@app.post("/api/v1/eu/fmd/flush-offline", dependencies=[Depends(verify_service_api_key)])
def fmd_flush_offline(tenant_id: Annotated[str, Query(min_length=1)]):
    return {"flushed_art29_packs": storage.flush_art29_offline_buffer(tenant_id=tenant_id)}


@app.post("/api/v1/eu/tse/sign", dependencies=[Depends(verify_service_api_key)])
def tse_sign(req: TseSignRequest):
    secret = os.getenv("EU_TSE_SIGNING_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="EU_TSE_SIGNING_SECRET is not configured; receipts can't be signed.")
    return storage.sign_next(
        req.tse_serial_number,
        req.tenant_id,
        req.transaction_ref,
        lambda number, counter: sign_kassensichv_transaction(
            tse_serial_number=req.tse_serial_number,
            signature_counter=counter,
            transaction_number=number,
            process_type="Kassenbeleg-V1",
            gross_19_eur=req.gross_19_eur,
            gross_7_eur=req.gross_7_eur,
            gross_0_eur=req.gross_0_eur,
            cash_eur=req.cash_eur,
            non_cash_eur=req.non_cash_eur,
            tse_signing_secret=secret,
        ),
    )


@app.post("/api/v1/eu/zugferd/generate", dependencies=[Depends(verify_service_api_key)])
def zugferd_generate(req: XRechnungRequest):
    res = build_zugferd_en16931(
        invoice_id=req.invoice_id,
        issue_date=req.issue_date.isoformat(),
        seller_name=req.seller_name,
        seller_vat_id=req.seller_vat_id,
        buyer_name=req.buyer_name,
        net_total=req.net_total,
        vat_rate_pct=req.vat_rate_pct,
    )
    _archive(req.invoice_id, res["cii_xml"], "outbound_zugferd", req.tenant_id)
    return res


@app.post("/api/v1/eu/xrechnung/generate", dependencies=[Depends(verify_service_api_key)])
def xrechnung_generate(req: XRechnungRequest):
    data = {**req.model_dump(exclude={"tenant_id"}), "issue_date": req.issue_date.isoformat()}
    res = build_xrechnung_en16931_xml(**data)
    _archive(req.invoice_id, res["xml"], "outbound", req.tenant_id)
    return res


@app.post("/api/v1/eu/xrechnung/parse", dependencies=[Depends(verify_service_api_key)])
def xrechnung_parse(req: XmlDocument):
    if not req.xml:
        raise HTTPException(status_code=422, detail="Missing 'xml' field in payload.")
    try:
        parsed = parse_incoming_xrechnung_xml(req.xml)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if parsed["invoice_id"]:
        _archive(parsed["invoice_id"], req.xml, "inbound", req.tenant_id, party=parsed["supplier_vat_id"] or parsed["supplier_name"])
    return parsed


@app.post("/api/v1/eu/zugferd/parse", dependencies=[Depends(verify_service_api_key)])
def zugferd_parse(req: XmlDocument):
    """Parse an incoming ZUGFeRD EN 16931 CII XML or embedded PDF/A-3 payload (CMP-EU-02)."""
    raw_xml = req.xml
    if not raw_xml and req.pdf_base64:
        try:
            text = base64.b64decode(req.pdf_base64, validate=True).decode("utf-8", errors="ignore")
        except binascii.Error as exc:
            raise HTTPException(status_code=422, detail="'pdf_base64' is not valid base64.") from exc
        start = text.find("<rsm:CrossIndustryInvoice")
        end = text.find("</rsm:CrossIndustryInvoice>")
        if start >= 0 and end > start:
            raw_xml = text[start : end + len("</rsm:CrossIndustryInvoice>")]
    if not raw_xml:
        raise HTTPException(status_code=422, detail="Provide 'xml' or 'pdf_base64' containing ZUGFeRD CII XML.")
    try:
        parsed = parse_incoming_zugferd_xml(parse_xml(raw_xml))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if parsed["invoice_id"]:
        _archive(parsed["invoice_id"], raw_xml, "inbound_zugferd", req.tenant_id, party=parsed.pop("seller"))
    return {"format": "ZUGFeRD_EN16931", "invoice_id": parsed["invoice_id"], "grand_total": parsed["grand_total"]}


@app.post("/api/v1/eu/datev/export", dependencies=[Depends(verify_service_api_key)])
def datev_export(req: DatevRequest):
    try:
        return {"csv": export_datev_buchungsstapel_csv(req.entries)}
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid entry: {exc}") from exc
