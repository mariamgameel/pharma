"""Stock Cycle Count variance calculation (STK-05).

Counts are posted by the till through `till_catalog.sync_stock_change`.
"""

from __future__ import annotations

from typing import Any


def calculate_stock_count_variances(count_lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute per-line qty & cost variances for shelf/category stock counts (STK-05)."""
    evaluated = []
    total_variance_value = 0.0
    lines_with_variance = 0

    for line in count_lines:
        system_qty = float(line.get("system_qty") or 0)
        counted_qty = float(line.get("counted_qty") or 0)
        unit_cost = float(line.get("unit_cost") or 0)
        variance_qty = round(counted_qty - system_qty, 2)
        variance_value = round(variance_qty * unit_cost, 2)
        if abs(variance_qty) > 0.001:
            lines_with_variance += 1
        total_variance_value += variance_value
        evaluated.append(
            {
                "item_code": line.get("item_code"),
                "batch_no": line.get("batch_no"),
                "system_qty": system_qty,
                "counted_qty": counted_qty,
                "variance_qty": variance_qty,
                "variance_value": variance_value,
            }
        )

    return {
        "lines": evaluated,
        "lines_with_variance": lines_with_variance,
        "total_variance_value": round(total_variance_value, 2),
    }
