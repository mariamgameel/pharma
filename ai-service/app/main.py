"""FastAPI entrypoint for Nexus PharmaOS AI Analytics Premium Tier (SRS §6)."""

from __future__ import annotations

import hmac
import os
import secrets
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.analytics import (
    assign_consent_gated_segments,
    build_customer_360,
    build_winback_offers,
    compute_retention_cohorts,
    discover_basket_bundles,
    score_rfm_and_clv,
)
from app.assistant import answer_tenant_data_question
from app.predictions import (
    build_reorder_suggestion,
    calculate_mape,
    detect_cashier_anomalies,
    detect_sales_anomalies,
    detect_supplier_price_changes,
    evaluate_batch_expiry_transfer_alert,
    forecast_item_demand,
    predict_next_refill_date,
)
from app.pseudonym import pseudonymize_customer_id

app = FastAPI(title="Nexus PharmaOS - AI Analytics Premium Tier", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:4173", "http://localhost:4173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_EPHEMERAL_DEV_SALT = secrets.token_hex(32)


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
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header.")


def get_pseudonym_salt() -> str:
    """Require AI_PSEUDONYM_SALT in production; never fall back to a static hardcoded secret."""
    salt = os.getenv("AI_PSEUDONYM_SALT", "").strip()
    if salt:
        return salt
    if os.getenv("NEXUS_ALLOW_UNAUTHENTICATED_DEV") == "1":
        return _EPHEMERAL_DEV_SALT
    raise HTTPException(
        status_code=503,
        detail="AI_PSEUDONYM_SALT is not configured; service is failing closed.",
    )


@app.exception_handler(ValueError)
async def value_error_handler(_request: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(TypeError)
async def type_error_handler(_request: Request, exc: TypeError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


class DemandForecastRequest(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    item_code: str = Field(min_length=1, max_length=128)
    branch: str = Field(min_length=1, max_length=128)
    daily_sales: list[float] = Field(max_length=3650)
    current_stock: float = Field(ge=0)
    horizon_days: int = Field(default=28, ge=1, le=365)
    seasonality_multiplier: float = Field(default=1.0, gt=0, le=10.0)
    history_days: int | None = Field(default=None, ge=0, le=36500)
    lead_time_days: int = Field(default=3, ge=0, le=365)
    safety_days: int = Field(default=7, ge=0, le=365)
    pack_size: int = Field(default=1, ge=1, le=10000)
    expiring_soon_units: float = Field(default=0.0, ge=0)


class CustomerSegmentRequest(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    country_pack: str = Field(default="Egypt", min_length=1, max_length=64)
    top_10_spend_threshold: float = Field(default=5000.0, ge=0)
    customers: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)


class BasketAnalysisRequest(BaseModel):
    baskets: list[Annotated[list[str], Field(max_length=100)]] = Field(max_length=5000)
    min_support_count: int = Field(default=2, ge=1, le=5000)


class ExpiryRiskRequest(BaseModel):
    item_code: str = Field(min_length=1, max_length=128)
    source_branch: str = Field(min_length=1, max_length=128)
    batch_qty: float = Field(ge=0)
    unit_cost: float = Field(ge=0)
    days_until_expiry: int
    source_daily_velocity: float = Field(ge=0)
    peer_branch_velocities: dict[str, float] = Field(default_factory=dict, max_length=500)


class CashierShift(BaseModel):
    cashier: str | None = None
    shift_id: str | None = None
    void_and_discount_total: float = Field(default=0.0, ge=0)
    returns_total: float = Field(default=0.0, ge=0)


class CashierAnomalyRequest(BaseModel):
    shifts: list[CashierShift] = Field(max_length=10000)


class MapeRequest(BaseModel):
    actuals: list[float] = Field(default_factory=list, max_length=10000)
    forecasts: list[float] = Field(default_factory=list, max_length=10000)


class Customer360Request(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    customer_id: str = Field(default="", max_length=128)
    customer_token: str | None = Field(default=None, max_length=128)
    orders: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)


class CustomerCohortsRequest(BaseModel):
    customer_months: list[dict[str, Any]] = Field(default_factory=list, max_length=20000)


class WinbackRequest(BaseModel):
    country_pack: str = Field(default="Egypt", min_length=1, max_length=64)
    customers: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)


class PriceWatchRequest(BaseModel):
    price_pairs: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    threshold_pct: float = Field(default=5.0, ge=0, le=1000.0)


class DailyRevenueRow(BaseModel):
    date: str | None = None
    branch: str | None = None
    revenue: float = 0.0


class SalesAnomalyRequest(BaseModel):
    daily_revenues: list[DailyRevenueRow] = Field(default_factory=list, max_length=10000)


class RefillsDueRequest(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    customers: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)


class BenchmarksRequest(BaseModel):
    benchmark_opt_in: bool = False
    country_pack: str = Field(default="Egypt", min_length=1, max_length=64)


class AssistantAskRequest(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=2000)
    branch: str | None = Field(default=None, max_length=128)


@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-analytics-premium", "guardrails": ["human_in_loop", "tenant_isolated", "pseudonymized_pii"]}


@app.post("/api/v1/ai/forecast/demand", dependencies=[Depends(verify_service_api_key)])
def demand_and_reorder(req: DemandForecastRequest):
    fc = forecast_item_demand(
        daily_sales=req.daily_sales,
        horizon_days=req.horizon_days,
        seasonality_multiplier=req.seasonality_multiplier,
        history_days=req.history_days,
    )
    reorder = build_reorder_suggestion(
        item_code=req.item_code,
        branch=req.branch,
        daily_forecast=fc["daily_forecast"],
        current_stock=req.current_stock,
        lead_time_days=req.lead_time_days,
        safety_days=req.safety_days,
        pack_size=req.pack_size,
        expiring_soon_units=req.expiring_soon_units,
    )
    return {"tenant_id": req.tenant_id, "forecast": fc, "reorder_suggestion": reorder}


@app.post("/api/v1/ai/customers/segments", dependencies=[Depends(verify_service_api_key)])
def customer_segments(req: CustomerSegmentRequest):
    salt = get_pseudonym_salt()
    results = []
    for c in req.customers:
        token = c.get("customer_token") or pseudonymize_customer_id(req.tenant_id, str(c.get("customer_id", "")), salt)
        enriched = {**c, "customer_token": token}
        rfm = score_rfm_and_clv(enriched)
        seg = assign_consent_gated_segments(enriched, req.top_10_spend_threshold, req.country_pack)
        refill = predict_next_refill_date(c.get("chronic_purchase_dates", [])) if c.get("consent_ai_health_segments") else None
        results.append({**rfm, **seg, "next_refill": refill})
    return {"tenant_id": req.tenant_id, "country_pack": req.country_pack, "customers": results}


@app.post("/api/v1/ai/basket/bundles", dependencies=[Depends(verify_service_api_key)])
def basket_bundles(req: BasketAnalysisRequest):
    return {"bundles": discover_basket_bundles(req.baskets, req.min_support_count)}


@app.post("/api/v1/ai/alerts/expiry-risk", dependencies=[Depends(verify_service_api_key)])
def expiry_risk_alert(req: ExpiryRiskRequest):
    alert = evaluate_batch_expiry_transfer_alert(**req.model_dump())
    return {"alert": alert}


@app.post("/api/v1/ai/anomalies/cashiers", dependencies=[Depends(verify_service_api_key)])
def cashier_anomalies(req: CashierAnomalyRequest):
    return {"anomalies": detect_cashier_anomalies([s.model_dump() for s in req.shifts])}


@app.post("/api/v1/ai/metrics/mape", dependencies=[Depends(verify_service_api_key)])
def forecast_accuracy(req: MapeRequest):
    return {"mape_pct": calculate_mape(req.actuals, req.forecasts)}


@app.post("/api/v1/ai/customers/360", dependencies=[Depends(verify_service_api_key)])
def customer_360(req: Customer360Request):
    salt = get_pseudonym_salt()
    token = req.customer_token or pseudonymize_customer_id(req.tenant_id, req.customer_id, salt)
    return build_customer_360(token, req.orders)


@app.post("/api/v1/ai/customers/cohorts", dependencies=[Depends(verify_service_api_key)])
def customer_cohorts(req: CustomerCohortsRequest):
    return {"cohorts": compute_retention_cohorts(req.customer_months)}


@app.post("/api/v1/ai/alerts/winback", dependencies=[Depends(verify_service_api_key)])
def winback_alerts(req: WinbackRequest):
    return {"offers": build_winback_offers(req.customers, req.country_pack)}


@app.post("/api/v1/ai/alerts/price-watch", dependencies=[Depends(verify_service_api_key)])
def price_watch_alerts(req: PriceWatchRequest):
    return {"alerts": detect_supplier_price_changes(req.price_pairs, req.threshold_pct)}


@app.post("/api/v1/ai/anomalies/sales", dependencies=[Depends(verify_service_api_key)])
def sales_anomalies(req: SalesAnomalyRequest):
    return {"anomalies": detect_sales_anomalies([r.model_dump() for r in req.daily_revenues])}


@app.post("/api/v1/ai/alerts/refills-due", dependencies=[Depends(verify_service_api_key)])
def refills_due_alerts(req: RefillsDueRequest):
    """Return consent-gated list of chronic refill customers due this week (AI-ALR-03, DP-02)."""
    salt = get_pseudonym_salt()
    due = []
    for c in req.customers:
        if not c.get("consent_refill_reminders"):
            continue
        refill = predict_next_refill_date(c.get("chronic_purchase_dates") or [])
        if refill:
            token = c.get("customer_token") or pseudonymize_customer_id(req.tenant_id, str(c.get("customer_id", "")), salt)
            due.append(
                {
                    "customer_token": token,
                    "item_code": c.get("item_code") or "",
                    "next_refill": refill,
                    "consent_verified": True,
                    "recommended_channel": "WhatsApp",
                    "requires_human_approval": True,
                }
            )
    return {"tenant_id": req.tenant_id, "due_count": len(due), "refills_due": due}


@app.post("/api/v1/ai/benchmarks", dependencies=[Depends(verify_service_api_key)])
def anonymized_benchmarks(req: BenchmarksRequest):
    """Aggregated anonymized cross-tenant benchmarks strictly requiring tenant opt-in (AI-GRD-03)."""
    if not req.benchmark_opt_in:
        return {
            "opt_in": False,
            "message": "Tenant has not opted in to anonymized cross-tenant benchmarks.",
            "benchmarks": None,
        }
    # No other pharmacy's figures are collected yet, so there is nothing to compare with.
    return {
        "opt_in": True,
        "country_pack": req.country_pack,
        "message": "Not enough pharmacies share figures yet.",
        "benchmarks": None,
    }


@app.post("/api/v1/ai/assistant/ask", dependencies=[Depends(verify_service_api_key)])
def assistant_ask(req: AssistantAskRequest):
    return answer_tenant_data_question(tenant_id=req.tenant_id, question=req.question, branch=req.branch)
