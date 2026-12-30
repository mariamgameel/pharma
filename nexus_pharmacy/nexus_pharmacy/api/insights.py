"""Insight cards for the till, calculated from this pharmacy's own sales and stock (AI-ALR-01, 02, 05).

Plain arithmetic, no AI model. Nothing is guessed: with too little history the cards that need it are left out.
Nothing is ordered or moved: accepting a card creates a draft Material Request for a person to check (AI-GRD-02).
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, timedelta
from itertools import combinations
from typing import Any, cast

from nexus_pharmacy.api.security import (
    MANAGEMENT_ROLES,
    STOCK_ROLES,
    assert_branch,
    assert_company_access,
    assert_pos_profile,
    log_audit_event,
    require_role,
    require_till_or,
    service_headers,
    validate_service_url,
)
from nexus_pharmacy.api.till_catalog import sellable_batches

WINDOW_DAYS = 28
MIN_HISTORY_DAYS = 14
LEAD_DAYS = 3  # when the item has no lead time of its own
SAFETY_DAYS = 7
COVER_DAYS = 21  # an order lasts this long after it arrives
EXPIRY_DAYS = 90
MIN_BASKETS = 50
MIN_TOGETHER = 5
MAX_CARDS = 20  # of each kind


def forecast_error(daily: list[float]) -> float | None:
    """How far off, in percent, this method would have been for the last 7 days. None without 4 weeks of sales."""
    if len(daily) < WINDOW_DAYS or sum(daily[-7:]) <= 0:
        return None
    before = daily[:-7]
    expected = sum(before) / len(before) * 7
    return round(abs(expected - sum(daily[-7:])) / sum(daily[-7:]) * 100, 1)


def reorder(daily: list[float], stock: float, incoming: float, lead_days: int, per_pack: int) -> dict | None:
    """Order suggestion when stock and open orders won't last until a new delivery plus a safety week."""
    rate = sum(daily) / len(daily) if daily else 0
    if rate <= 0:
        return None
    available = max(0.0, stock) + incoming
    if available / rate >= lead_days + SAFETY_DAYS:
        return None
    days = lead_days + COVER_DAYS
    spread = 1.28 * math.sqrt(sum((x - rate) ** 2 for x in daily) / len(daily) * days)  # about 80% of cases
    packs = lambda units: max(0, math.ceil(round((units - available) / per_pack, 6)))
    return {
        "days_left": int(max(0.0, stock) / rate),
        "packs": packs(rate * days),
        "packs_low": packs(rate * days - spread),
        "packs_high": packs(rate * days + spread),
        "cover_days": COVER_DAYS,
        "error_pct": forecast_error(daily),
    }


def expiry_risks(batches: list[dict], rate: float | None) -> list[dict]:
    """Units of one item likely to expire on the shelf, selling the earliest expiry first. Rate None: not known yet."""
    out, sold_by_then = [], 0.0
    for b in sorted(batches, key=lambda b: b["days"]):
        if b["days"] <= 0:
            out.append({**b, "at_risk": b["qty"]})
            continue
        if b["days"] > EXPIRY_DAYS:
            break
        can_sell = max(0.0, (rate or 0) * b["days"] - sold_by_then)
        sells = min(b["qty"], can_sell)
        sold_by_then += sells
        at_risk = math.floor(round(b["qty"] - sells, 6))
        if at_risk > 0:
            out.append({**b, "at_risk": at_risk})
    return out


def pairs(baskets: list[set[str]]) -> list[dict]:
    """Items bought together clearly more often than chance."""
    if len(baskets) < MIN_BASKETS:
        return []
    single = Counter(i for b in baskets for i in b)
    both = Counter(p for b in baskets for p in combinations(sorted(b), 2))
    out: list[dict[str, Any]] = []
    for (a, b), n in both.items():
        first, second = (a, b) if single[a] <= single[b] else (b, a)
        if n >= MIN_TOGETHER and n * len(baskets) >= 1.5 * single[a] * single[b]:
            out.append({"first": first, "second": second, "together": n, "baskets": len(baskets),
                        "share_pct": round(n / single[first] * 100)})
    return sorted(out, key=lambda p: int(p["together"]), reverse=True)[:3]


def _daily_sales(warehouse: str, start: date, days: int) -> dict[str, list[float]]:
    """Units sold per day, less returns, for complete days only."""
    import frappe
    from frappe.utils import getdate

    out: dict[str, list[float]] = {}
    rows: list[Any] = cast(
        list[Any],
        frappe.db.sql(
            """
            SELECT pii.item_code, pi.posting_date, SUM(pii.stock_qty)
            FROM `tabPOS Invoice` pi
            JOIN `tabPOS Invoice Item` pii ON pii.parent = pi.name
            JOIN `tabPOS Profile` pp ON pp.name = pi.pos_profile
            WHERE pi.docstatus = 1 AND pp.warehouse = %s AND pi.posting_date >= %s AND pi.posting_date < %s
            GROUP BY 1, 2
            """,
            (warehouse, start, start + timedelta(days=days)),
        ),
    )
    for item, day, qty in rows:
        day_dt = getdate(day)
        if day_dt is None:
            continue
        out.setdefault(str(item), [0.0] * days)[(day_dt - start).days] = float(qty or 0)
    return out


def _history(warehouse: str, today: date) -> int:
    """Complete days since this branch's first sale, up to the window."""
    import frappe
    from frappe.utils import getdate

    rows: list[Any] = cast(
        list[Any],
        frappe.db.sql(
            """SELECT MIN(pi.posting_date) FROM `tabPOS Invoice` pi JOIN `tabPOS Profile` pp ON pp.name = pi.pos_profile
            WHERE pi.docstatus = 1 AND pp.warehouse = %s""",
            (warehouse,),
        ),
    )
    first_raw = rows[0][0] if rows and rows[0] else None
    first = getdate(first_raw) if first_raw else None
    return min(WINDOW_DAYS, (today - first).days) if first else 0


def _on_order(warehouse: str) -> tuple[dict[str, float], dict[str, str]]:
    """Units already ordered or requested for this branch, and the draft request waiting per item."""
    import frappe

    incoming: dict[str, float] = {}
    order_rows: list[Any] = cast(
        list[Any],
        frappe.db.sql(
            """
            SELECT poi.item_code, SUM(GREATEST(poi.stock_qty - poi.received_qty * poi.conversion_factor, 0))
            FROM `tabPurchase Order` po JOIN `tabPurchase Order Item` poi ON poi.parent = po.name
            WHERE po.docstatus = 1 AND po.status NOT IN ('Closed', 'Completed') AND poi.warehouse = %(w)s GROUP BY 1
            UNION ALL
            SELECT mri.item_code, SUM(GREATEST(mri.stock_qty - mri.ordered_qty, 0))
            FROM `tabMaterial Request` mr JOIN `tabMaterial Request Item` mri ON mri.parent = mr.name
            WHERE mr.docstatus = 1 AND mr.status NOT IN ('Stopped', 'Cancelled', 'Received', 'Transferred') AND mri.warehouse = %(w)s GROUP BY 1
            """,
            {"w": warehouse},
        ),
    )
    for item, qty in order_rows:
        incoming[str(item)] = incoming.get(str(item), 0.0) + float(qty or 0)
    drafts: dict[str, str] = {}
    draft_rows: list[Any] = cast(
        list[Any],
        frappe.db.sql(
            """SELECT mr.name, mr.material_request_type, mri.item_code, mri.from_warehouse, mri.warehouse
            FROM `tabMaterial Request` mr JOIN `tabMaterial Request Item` mri ON mri.parent = mr.name WHERE mr.docstatus = 0"""
        ),
    )
    for name, kind, item, source, target in draft_rows:
        if kind == "Purchase" and target == warehouse:
            drafts[f"reorder:{item}"] = str(name)
        elif kind == "Material Transfer" and source == warehouse:
            drafts[f"transfer:{item}"] = str(name)
    return incoming, drafts


def get_insights(pos_profile: str) -> dict:
    import frappe
    from frappe.utils import getdate, now_datetime

    require_till_or(STOCK_ROLES)
    warehouse = assert_pos_profile(pos_profile)
    today = getdate() or date.today()
    days = _history(warehouse, today)
    ready = days >= MIN_HISTORY_DAYS
    sales = _daily_sales(warehouse, today - timedelta(days=days), days) if ready else {}
    incoming, drafts = _on_order(warehouse)

    items: dict[str, Any] = {
        str(i["name"]): i
        for i in cast(
            list[dict[str, Any]],
            frappe.get_all(
                "Item",
                {"disabled": 0, "is_stock_item": 1, "is_sales_item": 1},
                ["name", "item_name", "brand_name_ar", "brand_name_en", "units_per_pack", "lead_time_days", "is_rx_only", "creation"],
            ),
        )
    }
    names = lambda code: {"name_ar": items[code].get("brand_name_ar") or items[code].get("item_name"), "name_en": items[code].get("brand_name_en") or items[code].get("item_name")}
    cost: dict[str, Any] = dict(cast(list[Any], frappe.get_all("Bin", {"warehouse": warehouse}, ["item_code", "valuation_rate"], as_list=True)))

    batches: dict[str, list[dict]] = {}
    stock = {b: q for b, q in sellable_batches(warehouse).items() if q >= 1}
    for b in cast(list[dict[str, Any]], frappe.get_all("Batch", {"name": ["in", list(stock) or [""]]}, ["name", "item", "expiry_date"])):
        exp_dt = getdate(b.get("expiry_date")) if b.get("expiry_date") else None
        b_item = str(b.get("item") or "")
        b_name = str(b.get("name") or "")
        if exp_dt and b_item in items:
            batches.setdefault(b_item, []).append({"batch_no": b_name, "days": (exp_dt - today).days, "qty": stock[b_name]})

    others: dict[str, dict[str, float]] = {}
    if ready:
        other_whs = cast(list[str], frappe.get_all("POS Profile", {"disabled": 0, "warehouse": ["!=", warehouse], "company": frappe.db.get_value("Warehouse", warehouse, "company")}, pluck="warehouse"))
        for w in set(other_whs):
            n = _history(w, today)
            if n >= MIN_HISTORY_DAYS:
                others[w] = {k: sum(v) / n for k, v in _daily_sales(w, today - timedelta(days=n), n).items()}

    orders, risks = [], []
    for code, item in items.items():
        # An item added last week has only been on sale since then.
        created_dt = getdate(item.creation) or today
        on_sale = min(days, max(1, (today - created_dt).days))
        daily = sales.get(code, [0.0] * days)[-on_sale:] if on_sale >= MIN_HISTORY_DAYS else []
        rate = sum(daily) / len(daily) if daily else None
        found = expiry_risks(batches.get(code, []), rate)
        lost = sum(r["at_risk"] for r in found)
        usable = sum(b["qty"] for b in batches.get(code, [])) - lost
        order = reorder(daily, usable, incoming.get(code, 0), int(item.lead_time_days or LEAD_DAYS), max(1, int(item.units_per_pack or 1)))
        if order and order["packs"]:
            orders.append({"id": f"reorder:{code}", "kind": "reorder", "item_code": code, **names(code), **order,
                           "draft": drafts.get(f"reorder:{code}")})
        for r in found:
            faster = max(((w, v.get(code, 0)) for w, v in others.items()), key=lambda x: x[1], default=(None, 0))
            move = r["days"] > 0 and faster[1] > max(rate or 0, 0) * 1.5 and faster[1] > 0
            risks.append({
                "id": f"expiry:{r['batch_no']}", "kind": "expiry", "item_code": code, **names(code), "batch_no": r["batch_no"],
                "days": r["days"], "units": r["at_risk"], "value": round(r["at_risk"] * float(cost.get(code) or 0), 2),
                "rate_known": rate is not None, "to_warehouse": faster[0] if move else None,
                "draft": drafts.get(f"transfer:{code}") if move else None,
            })

    bundles = []
    if ready:
        baskets: dict[str, set[str]] = {}
        basket_rows: list[Any] = cast(
            list[Any],
            frappe.db.sql(
                """SELECT pi.name, pii.item_code FROM `tabPOS Invoice` pi JOIN `tabPOS Invoice Item` pii ON pii.parent = pi.name
                JOIN `tabPOS Profile` pp ON pp.name = pi.pos_profile
                WHERE pi.docstatus = 1 AND pi.is_return = 0 AND pp.warehouse = %s AND pi.posting_date >= %s""",
                (warehouse, today - timedelta(days=days)),
            ),
        )
        for sale, code in basket_rows:
            basket = baskets.setdefault(str(sale), set())
            # Prescription medicines are not something to promote.
            if code in items and not items[code].is_rx_only:
                basket.add(str(code))
        for p in pairs(list(baskets.values())):
            a, b = names(p["first"]), names(p["second"])
            bundles.append({"id": f"pair:{p['first']}:{p['second']}", "kind": "pair", **p, "name_ar": a["name_ar"], "name_en": a["name_en"],
                            "other_ar": b["name_ar"], "other_en": b["name_en"]})

    return {
        "as_of": now_datetime().strftime("%Y-%m-%d %H:%M"),
        "history_days": days,
        "needed_days": MIN_HISTORY_DAYS,
        "cards": sorted(orders, key=lambda c: c["days_left"])[:MAX_CARDS]
        + sorted(risks, key=lambda c: (c["days"] > 0, -c["value"]))[:MAX_CARDS]
        + bundles,
    }


def create_draft(pos_profile: str, insight_id: str) -> dict:
    """Turn a card into a draft Material Request. The quantity is worked out again here, never taken from the till."""
    import frappe
    from frappe.utils import add_days, flt, nowdate

    require_role(STOCK_ROLES)
    assert_pos_profile(pos_profile)
    profile: Any = frappe.db.get_value("POS Profile", pos_profile, cast(Any, ["warehouse", "company"]), as_dict=True, for_update=True)
    if not isinstance(profile, dict):
        frappe.throw(f"POS Profile {pos_profile} was not found.")
    card = next((c for c in get_insights(pos_profile)["cards"] if c["id"] == insight_id), None)
    if not card:
        return {"status": "not_needed"}
    if card.get("draft"):
        return {"status": "exists", "draft": card["draft"]}
    row: dict[str, Any] = {"item_code": card["item_code"], "schedule_date": add_days(nowdate(), LEAD_DAYS)}
    kind = ""
    if card["kind"] == "reorder":
        kind = "Purchase"
        raw_per_pack: Any = frappe.db.get_value("Item", card["item_code"], "units_per_pack")
        per_pack = max(1, int(flt(raw_per_pack or 1)))
        row.update(qty=card["packs"] * per_pack, warehouse=profile.get("warehouse"))
    elif card["kind"] == "expiry" and card["to_warehouse"]:
        kind = "Material Transfer"
        row.update(qty=card["units"], from_warehouse=profile.get("warehouse"), warehouse=card["to_warehouse"],
                   description=f"{card['name_en']} - batch {card['batch_no']}, expires in {card['days']} days")
    else:
        frappe.throw("This insight has nothing to draft.")
    doc = frappe.get_doc({"doctype": "Material Request", "material_request_type": kind, "company": profile.get("company"),
                          "transaction_date": nowdate(), "schedule_date": row["schedule_date"], "items": [row]})
    doc.insert(ignore_permissions=True)
    log_audit_event(action="insight_draft_created", reference_doctype="Material Request", reference_name=doc.name or "", after_data=card)
    return {"status": "created", "draft": doc.name}


CUSTOMER_FACTS = """SELECT pi.customer, COUNT(DISTINCT pi.name) AS visits, SUM(pii.base_net_amount) AS spend, MAX(pi.posting_date) AS last_day, MIN(pi.posting_date) AS first_day,
        SUM(CASE WHEN i.dosage_form = 'Cosmetic' THEN pii.base_net_amount ELSE 0 END) AS cosmetics,
        MAX(CASE WHEN i.item_group LIKE '%%baby%%' OR i.item_group LIKE '%%Baby%%' THEN 1 ELSE 0 END) AS baby,
        SUM(CASE WHEN i.item_group LIKE '%%cold%%' OR i.item_group LIKE '%%Cold%%' OR i.atc_code LIKE 'R05%%' OR i.atc_code LIKE 'R06%%' THEN pii.base_net_amount ELSE 0 END) AS seasonal
    FROM `tabPOS Invoice` pi JOIN `tabPOS Invoice Item` pii ON pii.parent = pi.name JOIN `tabItem` i ON i.name = pii.item_code
    WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pi.is_return = 0 AND pi.posting_date >= %(year_ago)s AND pi.customer != 'Walk-in Customer'
      AND (%(branch)s IS NULL OR COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '') = %(branch)s)
    GROUP BY pi.customer ORDER BY spend DESC LIMIT 2000"""
SHIFT_FACTS = """SELECT COALESCE(NULLIF(pi.till_cashier, ''), pi.owner) AS cashier, pi.posting_date AS day,
        SUM(CASE WHEN pi.docstatus = 2 THEN ABS(pi.base_grand_total) WHEN pi.is_return = 0 THEN pi.base_discount_amount ELSE 0 END) AS voids_and_discounts,
        SUM(CASE WHEN pi.docstatus = 1 AND pi.is_return = 1 THEN ABS(pi.base_grand_total) ELSE 0 END) AS returned
    FROM `tabPOS Invoice` pi WHERE pi.company = %(company)s AND pi.docstatus > 0 AND pi.posting_date >= %(month_ago)s
      AND (%(branch)s IS NULL OR COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '') = %(branch)s)
    GROUP BY COALESCE(NULLIF(pi.till_cashier, ''), pi.owner), pi.posting_date ORDER BY day DESC LIMIT 1000"""
MONTH_FACTS = """SELECT DISTINCT pi.customer, SUBSTR(CAST(pi.posting_date AS CHAR), 1, 7) AS month FROM `tabPOS Invoice` pi
    WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pi.is_return = 0 AND pi.posting_date >= %(year_ago)s AND pi.customer != 'Walk-in Customer' LIMIT 20000"""
REVENUE_FACTS = """SELECT pi.posting_date AS day, COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '') AS branch, SUM(pi.base_net_total) AS revenue
    FROM `tabPOS Invoice` pi WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pi.posting_date >= %(month_ago)s AND pi.posting_date < %(today)s
      AND (%(branch)s IS NULL OR COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '') = %(branch)s)
    GROUP BY pi.posting_date, COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '')"""
PRICE_FACTS = """SELECT ip.item_code, ip.supplier, ip.price_list_rate AS asked, (
        SELECT r.rate FROM `tabPurchase Receipt Item` r JOIN `tabPurchase Receipt` h ON h.name = r.parent
        WHERE r.item_code = ip.item_code AND h.supplier = ip.supplier AND h.company = %(company)s AND h.docstatus = 1 AND r.rate > 0
        ORDER BY h.posting_date DESC, h.creation DESC LIMIT 1) AS paid
    FROM `tabItem Price` ip WHERE ip.buying = 1 AND COALESCE(ip.supplier, '') != '' LIMIT 5000"""
SOLD_FACTS = """SELECT pii.item_code, DATEDIFF(%(today)s, pi.posting_date) AS days_ago, SUM(pii.stock_qty) AS qty FROM `tabPOS Invoice Item` pii
    JOIN `tabPOS Invoice` pi ON pi.name = pii.parent WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pi.posting_date >= %(since)s AND pi.posting_date < %(today)s
      AND (%(branch)s IS NULL OR COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '') = %(branch)s)
    GROUP BY pii.item_code, pi.posting_date"""
TEST_DAYS = 28


def customer_facts(rows: list[dict], profiles: dict[str, dict], chronic: dict[str, int], today: date) -> list[dict[str, Any]]:
    """What the AI service may know: numbers under a stand-in number, never a name, phone or medicine. Repeat medicine only with consent."""
    out = []
    for n, r in enumerate(rows):
        p = profiles.get(r["customer"]) or {}
        visits, spend = int(r["visits"] or 0), float(r["spend"] or 0)
        first, last = date.fromisoformat(str(r["first_day"])[:10]), date.fromisoformat(str(r["last_day"])[:10])
        health = bool(p.get("consent_ai_health_segments"))
        out.append(
            {
                "customer_token": f"c{n}", "recency_days": (today - last).days, "visits_12m": visits, "spend_12m": round(spend, 2),
                "usual_interval_days": max(1, round((last - first).days / (visits - 1))) if visits > 1 else 30, "days_since_first_purchase": (today - first).days,
                "cosmetics_share": round(float(r["cosmetics"] or 0) / spend, 2) if spend > 0 else 0, "has_baby_items": bool(r["baby"]),
                "is_seasonal_buyer": spend > 0 and float(r["seasonal"] or 0) / spend > 0.5, "consent_ai_health_segments": health,
                "chronic_rx_repeat_count": chronic.get(r["customer"], 0) if health else 0, "consent_marketing": bool(p.get("consent_marketing")),
            }
        )
    return out


def get_ai_service_analytics(company: str, branch_warehouse: str | None = None) -> dict:
    """Everything the AI add-on works out about customers, tills, prices and its own accuracy (AI-CUS, AI-ALR, AI-GRD)."""
    import os
    import frappe
    import requests
    from frappe.utils import getdate

    person = require_role(MANAGEMENT_ROLES)
    branch = assert_branch(person, company, branch_warehouse or None)
    row: Any = frappe.db.get_value("Company", company, ["country_pack", "ai_analytics_addon", "benchmark_opt_in"], as_dict=True) or {}
    out: dict[str, Any] = {
        "available": False, "addon": bool(row.get("ai_analytics_addon")), "cashier_anomalies": [], "segment_counts": {}, "customers_analyzed": 0,
        "winback": [], "sales_anomalies": [], "price_alerts": [], "cohorts": [], "accuracy": None, "benchmark": "",
    }
    if not out["addon"]:
        return out
    ai_base = validate_service_url(os.getenv("AI_SERVICE_URL", "http://ai-service:8030"))
    country = str(row.get("country_pack") or "Egypt")
    today = getdate() or date.today()
    p = {"company": company, "branch": branch, "today": today, "year_ago": today - timedelta(days=365), "month_ago": today - timedelta(days=30), "since": today - timedelta(days=180 + TEST_DAYS)}
    read = lambda sql: [dict(r) for r in cast(list[Any], frappe.db.sql(sql, p, as_dict=True))]

    def ask(path: str, body: dict) -> dict:
        resp = requests.post(f"{ai_base}/api/v1/ai/{path}", json=body, headers=service_headers(), timeout=8)
        resp.raise_for_status()
        return resp.json() or {}

    buyers = read(CUSTOMER_FACTS)
    names = [r["customer"] for r in buyers]
    profiles = {
        c["name"]: c for c in cast(list[Any], frappe.get_all("Customer", filters={"name": ["in", names or [""]], "is_anonymized": 0}, fields=["name", "customer_name", "consent_marketing", "consent_ai_health_segments"]))
    }
    buyers = [r for r in buyers if r["customer"] in profiles]
    chronic: dict[str, int] = {}
    for c in cast(list[str], frappe.get_all("Customer Chronic Profile", filters={"customer": ["in", names or [""]]}, pluck="customer")):
        chronic[c] = chronic.get(c, 0) + 3  # a kept profile is a medicine taken again and again
    facts = customer_facts(buyers, profiles, chronic, today)
    who = {f["customer_token"]: profiles[r["customer"]] for f, r in zip(facts, buyers)}
    spends = sorted((f["spend_12m"] for f in facts), reverse=True)
    try:
        shifts = [
            {"cashier": str(r["cashier"]), "shift_id": str(r["day"]), "void_and_discount_total": max(0.0, float(r["voids_and_discounts"] or 0)), "returns_total": float(r["returned"] or 0)}
            for r in read(SHIFT_FACTS)
        ]
        out["cashier_anomalies"] = ask("anomalies/cashiers", {"shifts": shifts}).get("anomalies") or []
        out["available"] = True
        if facts:
            scored = ask("customers/segments", {
                "tenant_id": company, "country_pack": country, "customers": facts, "top_10_spend_threshold": spends[max(0, len(spends) // 10 - 1)],
            }).get("customers") or []
            for c in scored:
                for seg in c.get("segments") or []:
                    out["segment_counts"][seg] = out["segment_counts"].get(seg, 0) + 1
            by_token = {c["customer_token"]: c for c in scored}
            leaving = [{**f, "segments": by_token[f["customer_token"]]["segments"], "churn_risk_60d": by_token[f["customer_token"]]["churn_risk_60d"]} for f in facts if f["customer_token"] in by_token]
            out["winback"] = [
                {"customer": who[o["customer_token"]]["name"], "name": who[o["customer_token"]]["customer_name"], "risk": o["churn_risk_60d"], "offer": o["suggested_offer"]}
                for o in ask("alerts/winback", {"country_pack": country, "customers": leaving}).get("offers") or [] if o["customer_token"] in who
            ][:20]
            first: dict[str, str] = {}
            months = read(MONTH_FACTS)
            for m in sorted(months, key=lambda m: str(m["month"])):
                first.setdefault(m["customer"], str(m["month"]))
            number = {c: f"m{n}" for n, c in enumerate(first)}
            out["cohorts"] = (ask("customers/cohorts", {
                "customer_months": [{"customer_token": number[m["customer"]], "first_month": first[m["customer"]], "active_month": str(m["month"])} for m in months]
            }).get("cohorts") or [])[-6:]
        days = [{"date": str(r["day"]), "branch": str(r["branch"]), "revenue": float(r["revenue"] or 0)} for r in read(REVENUE_FACTS)]
        for b in sorted({d["branch"] for d in days}):  # a small branch is not an odd day of a big one
            out["sales_anomalies"] += ask("anomalies/sales", {"daily_revenues": [d for d in days if d["branch"] == b]}).get("anomalies") or []
        pairs_ = [{"item_code": r["item_code"], "supplier": r["supplier"], "last_purchase_price": float(r["paid"] or 0), "current_supplier_price": float(r["asked"] or 0)} for r in read(PRICE_FACTS) if r["paid"]]
        out["price_alerts"] = (ask("alerts/price-watch", {"price_pairs": pairs_}).get("alerts") or [])[:30]
        out["accuracy"] = _forecast_accuracy(ask, company, branch, read(SOLD_FACTS))
        out["benchmark"] = str(ask("benchmarks", {"benchmark_opt_in": bool(row.get("benchmark_opt_in")), "country_pack": country}).get("message") or "")
    except (requests.RequestException, ValueError, KeyError):
        frappe.log_error(title="AI service")
        out["partial"] = True
    out["customers_analyzed"] = len(facts)
    return out


def _forecast_accuracy(ask, company: str, branch: str | None, rows: list[dict]) -> dict[str, Any] | None:
    """How far last month's forecasts would have been off, for the ten best sellers (AI-GRD-04)."""
    items: dict[str, list[float]] = {}
    for r in rows:
        ago = int(r["days_ago"])
        if 1 <= ago <= 180 + TEST_DAYS:
            items.setdefault(str(r["item_code"]), [0.0] * (180 + TEST_DAYS))[-ago] += float(r["qty"] or 0)
    oldest = max((int(r["days_ago"]) for r in rows), default=0)
    if oldest < 2 * TEST_DAYS:
        return None
    actual, expected = [], []
    for code, daily in sorted(items.items(), key=lambda x: -sum(x[1]))[:10]:
        known = [max(0.0, d) for d in daily[-oldest:-TEST_DAYS]]
        forecast = ask("forecast/demand", {
            "tenant_id": company, "item_code": code, "branch": branch or "all", "daily_sales": known, "current_stock": 0, "horizon_days": TEST_DAYS, "history_days": len(known),
        })["forecast"]
        actual.append(max(0.0, sum(daily[-TEST_DAYS:])))
        expected.append(float(forecast["predicted_units"]))
    return {"mape_pct": ask("metrics/mape", {"actuals": actual, "forecasts": expected})["mape_pct"], "items": len(actual), "days": TEST_DAYS}


def get_customer_360(company: str, customer: str) -> dict[str, Any]:
    """One customer's habits: visits, basket, branch, best hour to write (AI-CUS-01). Kinds of medicine only with consent."""
    import os
    import frappe
    import requests

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    c: Any = frappe.db.get_value("Customer", customer, ["consent_ai_health_segments", "is_anonymized"], as_dict=True)
    if not c or c["is_anonymized"] or not frappe.db.get_value("Company", company, "ai_analytics_addon"):
        return {"available": False}
    orders = []
    for r in cast(list[Any], frappe.db.sql(
        """SELECT pi.name, pi.base_grand_total AS total, COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse) AS branch, HOUR(pi.posting_time) AS hour,
            (SELECT p.mode_of_payment FROM `tabSales Invoice Payment` p WHERE p.parent = pi.name ORDER BY p.idx LIMIT 1) AS mode,
            (SELECT SUM(k.insurer_share) FROM `tabInsurance Claim` k WHERE k.pos_invoice = pi.name AND k.status != 'Cancelled') AS insurer_share
        FROM `tabPOS Invoice` pi WHERE pi.company = %(company)s AND pi.customer = %(customer)s AND pi.docstatus = 1 AND pi.is_return = 0
        ORDER BY pi.posting_date DESC LIMIT 200""", {"company": company, "customer": customer}, as_dict=True)):
        groups = frappe.db.sql("SELECT DISTINCT i.item_group FROM `tabPOS Invoice Item` x JOIN `tabItem` i ON i.name = x.item_code WHERE x.parent = %s", (r["name"],)) if c["consent_ai_health_segments"] else []
        orders.append({"total": float(r["total"] or 0), "branch": r["branch"], "hour": r["hour"], "payment_method": r["mode"], "insurer_share": float(r["insurer_share"] or 0), "channel": "POS", "categories": [g[0] for g in groups]})
    try:
        resp = requests.post(
            f"{validate_service_url(os.getenv('AI_SERVICE_URL', 'http://ai-service:8030'))}/api/v1/ai/customers/360",
            json={"tenant_id": company, "customer_token": "one", "orders": orders}, headers=service_headers(), timeout=8,
        )
        resp.raise_for_status()
        return {"available": True, **{k: v for k, v in resp.json().items() if k != "customer_token"}}
    except (requests.RequestException, ValueError):
        return {"available": False}


def execute_assistant_query(company: str, question: str, branch: str | None = None) -> dict:
    """Execute read-only, tenant-scoped SQL for the AI Data Assistant with strict medical-advice block (AI-ASK-01/02)."""
    import re
    import frappe

    require_role(MANAGEMENT_ROLES + ("Pharmacist", "Pharmacy Accountant"))
    assert_company_access(company)
    question = (question or "")[:1000]
    medical_rx = re.compile(
        r"(\bdiagnos\w*|\bprescribe\b|what dose|\bdosage\b|should i take|\btreat\b|\bcure\b|side effect|pregnancy|overdose|تشخيص|جرعة|أعالج|علاج ل|دواء ل)",
        re.IGNORECASE,
    )
    if medical_rx.search(question or ""):
        return {
            "allowed": False,
            "answer": "I cannot give medical advice, diagnoses, or dosing instructions. Please consult a licensed pharmacist.",
            "sql_query": None,
            "rows": [],
        }

    low = (question or "").lower()
    rows: list[dict] = []
    if any(k in low for k in ("expir", "صلاحية", "تنتهي", "verfall")):
        sql_display = (
            "SELECT b.item AS label, CONCAT(b.name, ' · ', b.expiry_date) AS value "
            "FROM `tabBatch` b JOIN `tabSerial and Batch Entry` sbe ON sbe.batch_no = b.name "
            "JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent "
            "WHERE b.disabled = 0 AND sbb.docstatus = 1 AND sbb.is_cancelled = 0 AND sbb.company = %s "
            "AND b.expiry_date <= DATE_ADD(CURDATE(), INTERVAL 60 DAY) "
            "GROUP BY b.name, b.item, b.expiry_date HAVING SUM(sbe.qty) > 0 ORDER BY b.expiry_date ASC LIMIT 10"
        )
        res: list[dict[str, Any]] = cast(list[dict[str, Any]], frappe.db.sql(sql_display, (company,), as_dict=True))
        rows = [{"label": str(r["label"]), "value": str(r["value"])} for r in res]
        answer = "Batches expiring within the next 60 days (live server data):"
    elif any(k in low for k in ("top", "best", "antibiotic", "أكثر", "مضاد", "الأعلى")):
        atc_clause = " AND COALESCE(i.atc_code, '') LIKE 'J01%%'" if any(k in low for k in ("antibiotic", "مضاد")) else ""
        sql_display = (
            "SELECT pii.item_code AS label, ROUND(SUM(pii.net_amount), 2) AS value "
            "FROM `tabPOS Invoice Item` pii JOIN `tabPOS Invoice` pi ON pi.name = pii.parent "
            "JOIN `tabItem` i ON i.name = pii.item_code "
            f"WHERE pi.company = %s AND pi.docstatus = 1 AND pi.posting_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY){atc_clause} "
            "GROUP BY pii.item_code ORDER BY value DESC LIMIT 10"
        )
        res = cast(list[dict[str, Any]], frappe.db.sql(sql_display, (company,), as_dict=True))
        rows = [{"label": str(r["label"]), "value": f"{float(r['value'] or 0):.2f}"} for r in res]
        answer = "Top-selling items over the last 30 days (live server data):"
    else:
        sql_display = (
            "SELECT CAST(posting_date AS CHAR) AS label, ROUND(SUM(grand_total), 2) AS value "
            "FROM `tabPOS Invoice` WHERE company = %s AND docstatus = 1 "
            "AND posting_date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY) "
            "GROUP BY posting_date ORDER BY posting_date DESC LIMIT 7"
        )
        res = cast(list[dict[str, Any]], frappe.db.sql(sql_display, (company,), as_dict=True))
        rows = [{"label": str(r["label"]), "value": f"{float(r['value'] or 0):.2f}"} for r in res]
        answer = "7-day sales summary (live server data):"

    return {"allowed": True, "answer": answer, "sql_query": sql_display, "rows": rows, "source": "erp-live-sql"}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_insights = frappe.whitelist(methods=["POST"])(get_insights)
        create_draft = frappe.whitelist(methods=["POST"])(create_draft)
        get_ai_service_analytics = frappe.whitelist(methods=["POST"])(get_ai_service_analytics)
        get_customer_360 = frappe.whitelist(methods=["POST"])(get_customer_360)
        execute_assistant_query = frappe.whitelist(methods=["POST"])(execute_assistant_query)
except ImportError:
    pass
