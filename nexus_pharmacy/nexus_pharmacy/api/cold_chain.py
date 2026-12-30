"""Cold-Chain Fridge Temperature Monitoring & Excursion Alerts (STK-08)."""

from __future__ import annotations

from typing import Any

FRIDGE_RANGE = (2.0, 8.0)


def evaluate_fridge_temperature(
    temp_celsius: float,
    min_c: float = 2.0,
    max_c: float = 8.0,
) -> dict[str, Any]:
    """Evaluate a fridge temperature reading against standard pharmaceutical 2-8C range (STK-08)."""
    out_of_range = temp_celsius < min_c or temp_celsius > max_c
    severity = "Normal"
    if temp_celsius < min_c:
        severity = "Freeze Risk (Too Cold)"
    elif temp_celsius > max_c:
        severity = "Heat Excursion (Too Warm)"
    return {
        "temperature_c": round(temp_celsius, 2),
        "min_c": min_c,
        "max_c": max_c,
        "out_of_range": out_of_range,
        "severity": severity,
    }


def log_fridge_reading(
    company: str,
    fridge_warehouse: str,
    temperature_c: float,
    source: str = "Manual",
) -> dict[str, Any]:
    """Record a cold-chain log entry and fire a role alert if out of range (STK-08)."""
    import frappe
    from nexus_pharmacy.api.notifications import send_role_notification
    from nexus_pharmacy.api.security import STAFF_ROLES, STOCK_ROLES, assert_warehouse_access, require_till_or

    require_till_or(STAFF_ROLES + STOCK_ROLES)
    assert_warehouse_access(fridge_warehouse, company)
    temperature_c = float(temperature_c)
    if not -90 <= temperature_c <= 100:  # also refuses NaN
        frappe.throw("This temperature is not possible.")
    # The allowed range is ours: a reading must not come with its own.
    min_c, max_c = FRIDGE_RANGE
    check = evaluate_fridge_temperature(temperature_c, min_c=min_c, max_c=max_c)
    doc = frappe.get_doc(
        {
            "doctype": "Cold Chain Temperature Log",
            "company": company,
            "fridge_warehouse": fridge_warehouse,
            "temperature_c": check["temperature_c"],
            "source": source,
            "out_of_range": 1 if check["out_of_range"] else 0,
            "severity": check["severity"],
        }
    )
    doc.insert(ignore_permissions=True)

    if check["out_of_range"]:
        send_role_notification(
            event_type="cold_chain_excursion",
            subject=f"Cold-Chain Alert: {fridge_warehouse} at {check['temperature_c']}C",
            message=f"Fridge {fridge_warehouse} recorded {check['temperature_c']}C ({check['severity']}). Inspect refrigerated stock immediately.",
            reference_doctype="Cold Chain Temperature Log",
            reference_name=doc.name or "",
            company=company,
        )
    return {"log": doc.name or "", **check}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        log_fridge_reading = frappe.whitelist(methods=["POST"])(log_fridge_reading)
except ImportError:
    pass
