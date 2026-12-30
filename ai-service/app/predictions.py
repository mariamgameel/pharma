"""Demand Forecasting, Reorder, Refill Intervals, Batch Expiry Risk & Cashier Anomalies (SRS §6.3, §6.4, §6.6)."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any


def forecast_item_demand(
    daily_sales: list[float],
    horizon_days: int = 28,
    seasonality_multiplier: float = 1.0,  # e.g., 1.25 for Ramadan/flu season
    history_days: int | None = None,
) -> dict[str, Any]:
    """Forecast daily & horizon demand with confidence range and rule-based fallback disclosure (AI-GRD-01)."""
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive.")

    n = len(daily_sales)
    effective_history = history_days if history_days is not None else n
    mode = "trend_moving_average (6m+ history)" if effective_history >= 180 else "rule_based_moving_average (<6 months history)"

    if n == 0:
        return {
            "method": mode,
            "data_days_used": 0,
            "daily_forecast": 0.0,
            "horizon_days": horizon_days,
            "predicted_units": 0.0,
            "confidence_range": [0.0, 0.0],
        }

    window = daily_sales[-28:] if n >= 28 else daily_sales
    mean_daily = sum(window) / len(window)
    variance = sum((x - mean_daily) ** 2 for x in window) / max(len(window), 1)
    std_dev = math.sqrt(variance) * seasonality_multiplier

    adjusted_daily = mean_daily * seasonality_multiplier
    predicted = round(adjusted_daily * horizon_days, 1)
    margin = round(1.28 * std_dev * math.sqrt(horizon_days), 1)  # ~80% confidence interval
    low = round(max(0.0, predicted - margin), 1)
    high = round(predicted + margin, 1)

    return {
        "method": mode,
        "data_days_used": len(window),
        "history_days_available": effective_history,
        "daily_forecast": round(adjusted_daily, 2),
        "horizon_days": horizon_days,
        "predicted_units": predicted,
        "confidence_range": [low, high],
    }


def calculate_mape(actuals: list[float], forecasts: list[float]) -> float:
    """Mean Absolute Percentage Error tracker per tenant (AI-GRD-04)."""
    pairs = [(a, f) for a, f in zip(actuals, forecasts) if a > 0]
    if not pairs:
        return 0.0
    return round((sum(abs(a - f) / a for a, f in pairs) / len(pairs)) * 100.0, 2)


def build_reorder_suggestion(
    item_code: str,
    branch: str,
    daily_forecast: float,
    current_stock: float,
    lead_time_days: int = 3,
    safety_days: int = 7,
    pack_size: int = 1,
    expiring_soon_units: float = 0.0,
) -> dict[str, Any]:
    """Compute smart reorder qty & stock-out date (AI-ALR-01, AI-GRD-02 human-in-the-loop)."""
    usable_stock = max(0.0, current_stock - expiring_soon_units)
    days_of_cover = round(usable_stock / daily_forecast, 1) if daily_forecast > 0 else 999.0
    target_stock = daily_forecast * (lead_time_days + safety_days)
    raw_order = max(0.0, target_stock - usable_stock)
    packs_to_order = math.ceil(raw_order / max(pack_size, 1)) if raw_order > 0 else 0

    stockout_date = (
        (date.today() + timedelta(days=int(days_of_cover))).isoformat()
        if days_of_cover < 365
        else None
    )

    return {
        "item_code": item_code,
        "branch": branch,
        "days_of_cover": days_of_cover,
        "estimated_stockout_date": stockout_date,
        "suggested_packs": packs_to_order,
        "requires_human_approval": True,
    }


def predict_next_refill_date(purchase_dates_iso: list[str]) -> dict[str, Any] | None:
    """Predict next refill date from historical purchase intervals (AI-ALR-03)."""
    if len(purchase_dates_iso) < 2:
        return None
    dates = sorted(date.fromisoformat(d) for d in purchase_dates_iso)
    intervals = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates)) if (dates[i] - dates[i - 1]).days > 0]
    if not intervals:
        return None
    avg_interval = round(sum(intervals) / len(intervals))
    next_date = dates[-1] + timedelta(days=avg_interval)
    return {
        "last_purchase": dates[-1].isoformat(),
        "average_interval_days": avg_interval,
        "predicted_next_refill": next_date.isoformat(),
        "requires_human_approval": True,
    }


def evaluate_batch_expiry_transfer_alert(
    item_code: str,
    source_branch: str,
    batch_qty: float,
    unit_cost: float,
    days_until_expiry: int,
    source_daily_velocity: float,
    peer_branch_velocities: dict[str, float],
) -> dict[str, Any] | None:
    """Detect units likely to expire unsold and recommend transfer to fastest-selling branch (AI-ALR-02)."""
    if days_until_expiry <= 0 or batch_qty <= 0:
        return None
    expected_sold = source_daily_velocity * days_until_expiry
    at_risk_units = round(max(0.0, batch_qty - expected_sold), 1)
    if at_risk_units <= 0:
        return None

    best_branch = None
    best_vel = source_daily_velocity
    for branch, vel in peer_branch_velocities.items():
        if branch != source_branch and vel > best_vel:
            best_vel = vel
            best_branch = branch

    speedup = round(best_vel / max(source_daily_velocity, 0.01), 1) if best_branch else 1.0
    return {
        "alert_type": "expiry_risk",
        "item_code": item_code,
        "source_branch": source_branch,
        "at_risk_units": at_risk_units,
        "at_risk_value_cost": round(at_risk_units * unit_cost, 2),
        "days_until_expiry": days_until_expiry,
        "recommended_transfer_branch": best_branch,
        "velocity_multiplier": speedup,
        "requires_human_approval": True,
    }


MAX_ANOMALY_RECORDS = 10000


def detect_cashier_anomalies(shifts: list[dict[str, Any]], z_threshold: float = 2.0) -> list[dict[str, Any]]:
    """Flag shifts with statistically anomalous voids, discounts, or returns using O(N) leave-one-out z-score (works for N >= 3) (AI-ALR-07)."""
    n = len(shifts)
    if n > MAX_ANOMALY_RECORDS:
        raise ValueError(f"shifts exceeds maximum allowed size of {MAX_ANOMALY_RECORDS}.")
    if n < 3:
        return []
    scores = [
        float(s.get("void_and_discount_total", 0)) + float(s.get("returns_total", 0))
        for s in shifts
    ]
    total_sum = sum(scores)
    total_sq_sum = sum(v * v for v in scores)
    m = n - 1

    anomalies = []
    for s, val in zip(shifts, scores):
        other_sum = total_sum - val
        other_sq_sum = total_sq_sum - (val * val)
        mean = other_sum / m
        variance = (other_sq_sum / m) - (mean * mean)
        if variance <= 1e-12 * max(1.0, mean * mean):
            std = 0.0
        else:
            std = math.sqrt(variance)
        if std <= 0:
            z = float("inf") if val > mean else 0.0
        else:
            z = (val - mean) / std
        if z >= z_threshold:
            anomalies.append(
                {
                    "alert_type": "cashier_anomaly",
                    "cashier": s.get("cashier"),
                    "shift_id": s.get("shift_id"),
                    "void_and_discount_total": val,
                    "z_score": round(min(z, 99.9), 2),
                    "requires_human_approval": True,
                }
            )
    return anomalies


def ramadan_eid_seasonality_factor(month: int, is_ramadan_or_eid: bool = False) -> float:
    """Return seasonal demand multiplier incorporating winter flu & Ramadan/Eid peaks (SRS §6.3)."""
    base = 1.25 if month in (11, 12, 1, 2) else 1.1 if month in (6, 7, 8) else 1.0
    if is_ramadan_or_eid:
        base *= 1.18
    return round(base, 3)


def detect_supplier_price_changes(
    price_pairs: list[dict[str, Any]],
    threshold_pct: float = 5.0,
) -> list[dict[str, Any]]:
    """Price Change Watch: flag items whose supplier price moved >= threshold_pct vs last purchase (SRS §6.3)."""
    alerts = []
    for row in price_pairs:
        prev = float(row.get("last_purchase_price") or 0)
        curr = float(row.get("current_supplier_price") or 0)
        if prev <= 0 or curr <= 0:
            continue
        pct = round(((curr - prev) / prev) * 100.0, 2)
        if abs(pct) >= threshold_pct:
            alerts.append(
                {
                    "alert_type": "price_change_watch",
                    "item_code": row.get("item_code"),
                    "supplier": row.get("supplier"),
                    "last_purchase_price": prev,
                    "current_supplier_price": curr,
                    "change_pct": pct,
                    "requires_human_approval": True,
                }
            )
    return alerts


def detect_sales_anomalies(
    daily_revenues: list[dict[str, Any]],
    z_threshold: float = 2.0,
) -> list[dict[str, Any]]:
    """Detect unusual daily sales drops or spikes per branch/item using O(N) leave-one-out z-score (SRS §6.3)."""
    n = len(daily_revenues)
    if n > MAX_ANOMALY_RECORDS:
        raise ValueError(f"daily_revenues exceeds maximum allowed size of {MAX_ANOMALY_RECORDS}.")
    if n < 4:
        return []
    vals = [float(r.get("revenue", 0)) for r in daily_revenues]
    total_sum = sum(vals)
    total_sq_sum = sum(v * v for v in vals)
    m = n - 1
    anomalies = []
    for row, val in zip(daily_revenues, vals):
        other_sum = total_sum - val
        other_sq_sum = total_sq_sum - (val * val)
        mean = other_sum / m
        variance = (other_sq_sum / m) - (mean * mean)
        if variance <= 1e-12 * max(1.0, mean * mean):
            continue
        std = math.sqrt(variance)
        if std <= 0:
            continue
        z = (val - mean) / std
        if abs(z) >= z_threshold:
            anomalies.append(
                {
                    "alert_type": "sales_anomaly",
                    "date": row.get("date"),
                    "branch": row.get("branch"),
                    "revenue": val,
                    "baseline_mean": round(mean, 2),
                    "z_score": round(z, 2),
                    "direction": "spike" if z > 0 else "drop",
                    "requires_human_approval": True,
                }
            )
    return anomalies
