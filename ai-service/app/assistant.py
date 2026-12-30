"""Bilingual Arabic/English AI Data Assistant (AI-ASK-01, AI-ASK-02).

Translates tenant-scoped business questions into transparent read-only SQL queries,
while strictly blocking any medical advice, diagnosis, or dosing questions (SRS §5.4, §6.5).
"""

from __future__ import annotations

import re
from typing import Any

MEDICAL_BLOCK_PATTERN = re.compile(
    r"(\bdiagnos\w*|\bprescribe\b|what dose|\bdosage\b|should i take|\btreat\b|\bcure\b|"
    r"side effect|safe during pregnancy|breastfeeding|\boverdose\b|contraindicat|drug interaction|"
    r"how many mg|medicine for\b|symptoms of\b|"
    r"تشخيص|جرعة|أعالج|اعالج|أخد دواء|اخد دواء|آخذ دواء|أخذ دواء|دواء للحامل|دواء ل|"
    r"علاج ل|روشتة ل|أفضل مضاد حيوي|افضل مضاد حيوي|مضاد حيوي ل|أحسن دواء|احسن دواء|ينفع أخد|ينفع اخد)",
    re.IGNORECASE,
)


def answer_tenant_data_question(
    tenant_id: str,
    question: str,
    branch: str | None = None,
) -> dict[str, Any]:
    """Generate a transparent, read-only tenant-scoped SQL query & answer (AI-ASK-01, AI-ASK-02)."""
    text = (question or "").strip()
    is_arabic = bool(re.search(r"[\u0600-\u06FF]", text))

    # Hard Medical-Device Boundary Guardrail (AI-ASK-02, SRS §5.4)
    if MEDICAL_BLOCK_PATTERN.search(text):
        return {
            "allowed": False,
            "refusal_reason": "medical_device_boundary",
            "answer": (
                "لا أستطيع تقديم نصائح طبية أو تشخيص أو جرعات. أنا مساعد تحليل بيانات المبيعات والمخزون فقط — يرجى استشارة صيدلي أو طبيب."
                if is_arabic
                else "I cannot provide medical advice, diagnosis, or dosing recommendations. I only answer pharmacy business analytics questions — please consult a licensed pharmacist or physician."
            ),
            "sql_query": None,
            "tenant_id": tenant_id,
        }

    low = text.lower()
    branch_clause = " AND branch = :branch" if branch else ""

    if any(k in low for k in ("antibiotic", "مضاد", "top", "أكثر", "best selling", "الأعلى")):
        category_filter = " AND atc_code LIKE 'J01%'" if ("antibiotic" in low or "مضاد" in low) else ""
        sql = (
            "SELECT item_code, brand_name, SUM(qty) AS units_sold, SUM(net_revenue) AS revenue "
            "FROM fact_sales_lines "
            f"WHERE tenant_id = :tenant_id AND sale_date >= CURRENT_DATE - INTERVAL '30 days'{category_filter}{branch_clause} "
            "GROUP BY item_code, brand_name ORDER BY revenue DESC LIMIT 10;"
        )
        summary = (
            "إليك استعلام أكثر الأصناف مبيعاً خلال آخر 30 يوماً (مقيد ببيانات صيدليتك فقط)."
            if is_arabic
            else "Here is the read-only query for your top-selling items over the last 30 days (strictly scoped to your tenant)."
        )
    elif any(k in low for k in ("expir", "صلاحية", "تنتهي")):
        sql = (
            "SELECT item_code, batch_no, branch, expiry_date, qty, (qty * unit_cost) AS cost_at_risk "
            "FROM fact_batch_stock "
            f"WHERE tenant_id = :tenant_id AND expiry_date <= CURRENT_DATE + INTERVAL '60 days'{branch_clause} "
            "ORDER BY expiry_date ASC;"
        )
        summary = (
            "إليك استعلام التشغيلات التي تنتهي صلاحيتها خلال 60 يوماً مرتبة بالأقرب."
            if is_arabic
            else "Here is the read-only query for batches expiring within the next 60 days ordered by earliest expiry."
        )
    else:
        sql = (
            "SELECT sale_date, COUNT(DISTINCT invoice_id) AS invoices, SUM(net_revenue) AS revenue, SUM(gross_profit) AS profit "
            "FROM fact_sales_lines "
            f"WHERE tenant_id = :tenant_id AND sale_date >= CURRENT_DATE - INTERVAL '7 days'{branch_clause} "
            "GROUP BY sale_date ORDER BY sale_date DESC;"
        )
        summary = (
            "إليك ملخص المبيعات والأرباح اليومية لآخر 7 أيام."
            if is_arabic
            else "Here is your 7-day sales and gross profit summary query."
        )

    return {
        "allowed": True,
        "tenant_id": tenant_id,
        "branch": branch or "All Branches",
        "answer": summary,
        "sql_query": sql,
        "read_only": True,
        "pii_sent_to_llm": False,
    }
