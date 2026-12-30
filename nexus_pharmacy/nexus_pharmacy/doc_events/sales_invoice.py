"""Invoices to other businesses: ETA e-invoice (CMP-EG-03), ZATCA standard invoice (CMP-SA-01), XRechnung (CMP-EU-02)."""

from __future__ import annotations

from datetime import datetime, timezone

from nexus_pharmacy.doc_events.pos_invoice import _enqueue_compliance


def egypt_lines(items: list, taxes: list) -> list[dict]:
    """Each line at its own price before VAT. The rate is the invoice's own, worked out from what was charged."""
    net = sum(abs(float(r.get("base_net_amount") or 0)) for r in items)
    vat = sum(abs(float(t.get("base_tax_amount") or 0)) for t in taxes)
    rate = round(vat / net, 4) if net else 0.0
    return [
        {"item_code": r["code"], "description": r.get("item_name") or r["code"], "qty": abs(float(r["qty"])), "unit_price": round(abs(float(r.get("base_net_amount") or 0)) / abs(float(r["qty"])), 5), "vat_rate": rate}
        for r in items
    ]


def on_submit_sales_invoice(doc, method=None):
    import frappe

    if doc.get("is_consolidated") or doc.get("is_pos") or doc.get("is_opening") == "Yes":
        return  # till sales were already reported one by one
    company = frappe.db.get_value("Company", doc.company, ["country_pack", "tax_id"], as_dict=True) or {}
    buyer_tax = str(doc.get("tax_id") or frappe.db.get_value("Customer", doc.customer, "tax_id") or "").strip()
    issued = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    country = company.get("country_pack") or "Egypt"
    net, gross = abs(float(doc.base_net_total or 0)), abs(float(doc.base_grand_total or 0))
    if country == "Egypt":
        if not buyer_tax or not company.get("tax_id"):
            frappe.msgprint("The tax authority needs the tax number of both the customer and the company. The invoice is sent once both are filled in.")
        items = [{**r.as_dict(), "code": frappe.db.get_value("Item", r.item_code, "egs_gs1_item_code") or r.item_code} for r in doc.items]
        payload = {
            "tenant_id": doc.company, "invoice_number": doc.name, "document_type": "C" if doc.is_return else "I", "issued_at": issued, "currency": "EGP",
            "issuer_rin": company.get("tax_id") or "", "issuer_name": doc.company, "receiver_rin": buyer_tax, "receiver_name": doc.customer_name,
            "items": egypt_lines(items, [t.as_dict() for t in doc.get("taxes") or []]),
        }
        _enqueue_compliance(doc.company, country, "ETA e-Invoice", "Sales Invoice", doc.name, payload)
    elif country == "Saudi Arabia":
        payload = {
            "tenant_id": doc.company, "branch_code": "B2B", "invoice_number": doc.name, "is_b2b": True, "seller_name": doc.company, "buyer_name": doc.customer_name, "issued_at": issued,
            "currency": "SAR", "is_credit_note": bool(doc.is_return), "original_invoice": doc.get("return_against") or "", "net_total": net, "vat_total": round(gross - net, 2), "grand_total": gross,
            "items": [{"item_code": r.item_code, "description": r.item_name, "qty": abs(float(r.qty)), "line_total": abs(float(r.base_net_amount or 0))} for r in doc.items],
        }
        _enqueue_compliance(doc.company, country, "ZATCA Phase 2", "Sales Invoice", doc.name, payload)
    elif country == "Germany" and not doc.is_return:
        payload = {
            "tenant_id": doc.company, "invoice_id": doc.name, "issue_date": str(doc.posting_date), "seller_name": doc.company, "seller_vat_id": company.get("tax_id") or "",
            "buyer_name": doc.customer_name, "buyer_leitweg_id": str(frappe.db.get_value("Customer", doc.customer, "leitweg_id") or ""), "net_total": net,
            "vat_rate_pct": round(100 * (gross - net) / net, 2) if net else 0,
            "items": [{"item_code": r.item_code, "description": r.item_name, "qty": float(r.qty), "line_total": float(r.base_net_amount or 0)} for r in doc.items],
        }
        _enqueue_compliance(doc.company, country, "XRechnung", "Sales Invoice", doc.name, payload)
