"""Customer Analytics (AI-CUS-01..05) & Consent-Gated Segments (SRS §6.2, DP-02, DP-03)."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Any


SAUDI_COUNTRY_ALIASES = {
    "saudi arabia", "saudi", "ksa", "sa", "sau", "kingdom of saudi arabia", "السعودية", "المملكة العربية السعودية",
}
HEALTH_SEGMENT_NAMES = {"regular refill buyers", "chronic category buyers"}


def is_saudi_country_pack(country_pack: str) -> bool:
    """Normalize Saudi country-pack aliases consistently across DP-03 checks."""
    name = " ".join((country_pack or "").replace("-", " ").replace("_", " ").replace(".", "").lower().split())
    return not name or name in SAUDI_COUNTRY_ALIASES  # with no country given, the strictest rule applies


def score_rfm_and_clv(customer_metrics: dict[str, Any]) -> dict[str, Any]:
    """Compute RFM (1-5), 12-month predicted CLV, and 60-day churn risk per pseudonymized customer."""
    recency_days = float(customer_metrics.get("recency_days", 999))
    freq_12m = int(customer_metrics.get("visits_12m", 0))
    spend_12m = float(customer_metrics.get("spend_12m", 0.0))
    avg_interval = float(customer_metrics.get("usual_interval_days", 30.0) or 30.0)

    r_score = 5 if recency_days <= 14 else 4 if recency_days <= 30 else 3 if recency_days <= 60 else 2 if recency_days <= 120 else 1
    f_score = 5 if freq_12m >= 12 else 4 if freq_12m >= 8 else 3 if freq_12m >= 4 else 2 if freq_12m >= 2 else 1
    m_score = 5 if spend_12m >= 10000 else 4 if spend_12m >= 5000 else 3 if spend_12m >= 2000 else 2 if spend_12m >= 500 else 1

    # Predicted 12-month CLV adjusted by recency decay
    retention_factor = max(0.15, min(1.0, 1.0 - (recency_days / max(avg_interval * 4.0, 120.0))))
    predicted_clv_12m = round(spend_12m * retention_factor, 2)

    # 60-day churn probability (0.0 to 1.0)
    gap_ratio = recency_days / max(avg_interval, 7.0)
    churn_prob = round(min(0.98, max(0.05, (gap_ratio - 0.8) / 2.5)), 2)

    return {
        "customer_token": customer_metrics["customer_token"],
        "rfm": {"R": r_score, "F": f_score, "M": m_score, "score": f"{r_score}{f_score}{m_score}"},
        "predicted_clv_12m": predicted_clv_12m,
        "churn_risk_60d": churn_prob,
    }


def assign_consent_gated_segments(
    customer: dict[str, Any],
    top_10_spend_threshold: float,
    country_pack: str = "Egypt",
) -> dict[str, Any]:
    """Assign behavioral & ATC segments while enforcing DP-02 (health consent) and DP-03 (Saudi PDPL marketing ban)."""
    has_health_consent = bool(customer.get("consent_ai_health_segments", False))
    spend_12m = float(customer.get("spend_12m", 0))
    recency_days = float(customer.get("recency_days", 999))
    usual_interval = float(customer.get("usual_interval_days", 30) or 30)
    days_since_first = float(customer.get("days_since_first_purchase", 999))
    cosmetics_share = float(customer.get("cosmetics_share", 0))
    chronic_rx_repeat_count = int(customer.get("chronic_rx_repeat_count", 0))
    has_baby_items = bool(customer.get("has_baby_items", False))
    seasonal_cluster = bool(customer.get("is_seasonal_buyer", False))

    segments: list[str] = []
    sensitive_excluded = False

    if spend_12m >= top_10_spend_threshold and top_10_spend_threshold > 0:
        segments.append("High spenders")
    if days_since_first <= 30:
        segments.append("New")
    if recency_days > (2 * usual_interval + 60):
        segments.append("Lost")
    elif recency_days >= (2 * usual_interval):
        segments.append("At risk")
    if cosmetics_share > 0.5:
        segments.append("Beauty and cosmetics")
    if has_baby_items:
        segments.append("Mother and baby")
    if seasonal_cluster:
        segments.append("Seasonal buyers")

    # Sensitive health segments require explicit consent (DP-02)
    if chronic_rx_repeat_count >= 3:
        if has_health_consent:
            segments.append("Regular refill buyers")
            segments.append("Chronic category buyers")
        else:
            sensitive_excluded = True

    # Saudi PDPL strictly bars health segments from marketing (DP-03), normalizing all region aliases
    is_saudi = is_saudi_country_pack(country_pack)
    can_market_health = (not is_saudi) and has_health_consent

    return {
        "customer_token": customer["customer_token"],
        "segments": segments,
        "sensitive_excluded_for_no_consent": sensitive_excluded,
        "health_marketing_allowed": can_market_health,
    }


MAX_BASKETS = 5000
MAX_ITEMS_PER_BASKET = 100


def discover_basket_bundles(baskets: list[list[str]], min_support_count: int = 2) -> list[dict[str, Any]]:
    """Find frequently co-purchased item pairs for shelf layout & bundles (AI-CUS-05, AI-ALR-05)."""
    if min_support_count < 1:
        raise ValueError("min_support_count must be >= 1.")
    if len(baskets) > MAX_BASKETS:
        raise ValueError(f"baskets exceeds maximum allowed size of {MAX_BASKETS}.")
    pair_counts: Counter[tuple[str, str]] = Counter()
    item_counts: Counter[str] = Counter()
    total = len(baskets)
    if total == 0:
        return []

    for basket in baskets:
        unique_items = sorted(set(str(item) for item in basket))
        if len(unique_items) > MAX_ITEMS_PER_BASKET:
            raise ValueError(f"basket exceeds maximum allowed unique items of {MAX_ITEMS_PER_BASKET}.")
        for item in unique_items:
            item_counts[item] += 1
        for pair in combinations(unique_items, 2):
            pair_counts[pair] += 1

    bundles = []
    for (a, b), count in pair_counts.most_common(10):
        if count < min_support_count:
            continue
        support = round(count / total, 3)
        conf_a_to_b = round(count / max(item_counts[a], 1), 3)
        conf_b_to_a = round(count / max(item_counts[b], 1), 3)
        prob_b = item_counts[b] / total
        lift = round(conf_a_to_b / max(prob_b, 1e-6), 3)
        bundles.append(
            {
                "items": [a, b],
                "co_occurrences": count,
                "support": support,
                "confidence": conf_a_to_b,
                "reverse_confidence": conf_b_to_a,
                "lift": lift,
                "requires_human_approval": True,
            }
        )
    return bundles


def build_customer_360(customer_token: str, orders: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a pseudonymized Customer 360 profile: visits, spend, basket size, categories, channels (AI-CUS-01)."""
    if not orders:
        return {
            "customer_token": customer_token,
            "visit_count": 0,
            "total_spend": 0.0,
            "avg_basket": 0.0,
            "insurance_share_pct": 0.0,
            "top_categories": [],
            "payment_methods": [],
            "preferred_branch": None,
            "preferred_channel": None,
            "best_send_hour": 18,
        }
    total_spend = sum(float(o.get("total", 0)) for o in orders)
    ins_spend = sum(float(o.get("insurer_share", 0)) for o in orders)
    cat_counts: Counter[str] = Counter()
    pay_counts: Counter[str] = Counter()
    branch_counts: Counter[str] = Counter()
    channel_counts: Counter[str] = Counter()
    hours: list[int] = []
    for o in orders:
        for cat in o.get("categories") or []:
            cat_counts[str(cat)] += 1
        if o.get("payment_method"):
            pay_counts[str(o["payment_method"])] += 1
        if o.get("branch"):
            branch_counts[str(o["branch"])] += 1
        if o.get("channel"):
            channel_counts[str(o["channel"])] += 1
        if o.get("hour") is not None:
            hours.append(int(o["hour"]) % 24)

    return {
        "customer_token": customer_token,
        "visit_count": len(orders),
        "total_spend": round(total_spend, 2),
        "avg_basket": round(total_spend / len(orders), 2),
        "insurance_share_pct": round((ins_spend / total_spend) * 100.0, 2) if total_spend > 0 else 0.0,
        "top_categories": [k for k, _ in cat_counts.most_common(5)],
        "payment_methods": [k for k, _ in pay_counts.most_common(3)],
        "preferred_branch": branch_counts.most_common(1)[0][0] if branch_counts else None,
        "preferred_channel": channel_counts.most_common(1)[0][0] if channel_counts else None,
        "best_send_hour": compute_best_send_time(hours),
    }


def compute_best_send_time(purchase_hours: list[int]) -> int:
    """Return the modal purchase hour (0-23) for optimal message delivery timing (AI-ALR-06)."""
    if not purchase_hours:
        return 18
    return Counter(int(h) % 24 for h in purchase_hours).most_common(1)[0][0]


def compute_retention_cohorts(customer_months: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute monthly retention cohorts by first-purchase month (AI-CUS-04)."""
    cohorts: dict[str, dict[int, set[str]]] = {}
    cohort_sizes: dict[str, set[str]] = {}
    for row in customer_months:
        tok = str(row["customer_token"])
        first_m = str(row["first_month"])[:7]
        active_m = str(row["active_month"])[:7]
        try:
            fy, fm = map(int, first_m.split("-"))
            ay, am = map(int, active_m.split("-"))
            offset = (ay - fy) * 12 + (am - fm)
        except ValueError:
            continue
        if offset < 0:
            continue
        cohort_sizes.setdefault(first_m, set()).add(tok)
        cohorts.setdefault(first_m, {}).setdefault(offset, set()).add(tok)

    out = []
    for cohort_month in sorted(cohorts):
        base = max(1, len(cohort_sizes.get(cohort_month, set())))
        retention = {
            f"m{off}": round((len(users) / base) * 100.0, 1)
            for off, users in sorted(cohorts[cohort_month].items())
        }
        out.append({"cohort_month": cohort_month, "cohort_size": base, "retention_pct": retention})
    return out


def build_winback_offers(customers: list[dict[str, Any]], country_pack: str = "Egypt") -> list[dict[str, Any]]:
    """Generate human-approved win-back offer suggestions for non-sensitive at-risk customers (AI-ALR-04, DP-03)."""
    is_saudi = is_saudi_country_pack(country_pack)
    offers = []
    for c in customers:
        if not c.get("consent_marketing"):
            continue
        # Saudi PDPL (DP-03): block chronic/health customers from marketing win-back offers
        segments_lower = {str(seg).strip().lower() for seg in (c.get("segments") or [])}
        is_chronic_or_health = (
            int(c.get("chronic_rx_repeat_count", 0) or 0) >= 3
            or bool(c.get("is_chronic", False))
            or bool(c.get("health_segment", False))
            or bool(segments_lower & HEALTH_SEGMENT_NAMES)
        )
        if is_saudi and is_chronic_or_health:
            continue
        churn = float(c.get("churn_risk_60d", 0))
        if churn < 0.55:
            continue
        best_hour = compute_best_send_time(c.get("purchase_hours") or [])
        offers.append(
            {
                "alert_type": "winback_offer",
                "customer_token": c["customer_token"],
                "churn_risk_60d": churn,
                "suggested_offer": "10% off OTC & Skincare bundle" if is_saudi else "10% loyalty bonus on next visit",
                "best_send_hour": best_hour,
                "requires_human_approval": True,
            }
        )
    return offers
