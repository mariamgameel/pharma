"""Insurance Co-Pay Split (INS-01, INS-02), Egypt TPA Batch CSV Export (INS-04), and Rejection/Resubmission (INS-05)."""

from __future__ import annotations

import csv
import io
import json
import math
from typing import Any

from nexus_pharmacy.api.security import (
    CLAIM_ROLES,
    STAFF_ROLES,
    assert_company_access,
    require_role,
    require_till_or,
    resolve_company,
    sanitize_csv_cell,
    service_headers,
    validate_service_url,
)

CLAIM_USES = ("claim", "preauthorization")


def _formulary_rows(contract_doc) -> list[dict[str, Any]]:
    """The contract's item rules. An override of 0 means "none": an empty percentage is stored as 0."""
    return [
        {
            "item_code": f.get("item_code"),
            "covered": bool(f.get("covered")),
            "copay_override_pct": float(f.get("copay_override_pct") or 0) or None,
            "requires_prior_auth": bool(f.get("requires_prior_auth")),
        }
        for f in (contract_doc.get("formulary_items") or [])
    ]


def contract_split(contract_doc, lines: list[dict[str, Any]]) -> dict[str, Any]:
    """What patient and insurer pay for these lines. The co-pay cap is for the whole visit, not for each line."""
    rules = _formulary_rows(contract_doc)
    copay_pct = float(contract_doc.get("copay_pct") or 0)
    cap = float(contract_doc.get("max_copay_cap") or 0)
    out = []
    for line in lines:
        amount = float(line.get("amount") or 0)
        cov = evaluate_formulary_coverage(str(line.get("item_code") or ""), rules, copay_pct)
        split = calculate_insurance_line_split(amount, cov["copay_pct"], None, cov["covered"])
        out.append(
            {
                "item_code": str(line.get("item_code") or ""), "amount": round(amount, 2), "covered": cov["covered"],
                "requires_prior_auth": cov["requires_prior_auth"], **split,
            }
        )
    covered = [x for x in out if x["covered"] and x["amount"] > 0]
    total = round(sum(x["patient_share"] for x in covered), 2)
    if cap > 0 and total > cap:
        left = cap
        for x in covered[:-1]:
            x["patient_share"] = round(x["patient_share"] * cap / total, 2)
            left -= x["patient_share"]
        covered[-1]["patient_share"] = max(0.0, round(left, 2))
        for x in covered:
            x["insurer_share"] = round(x["amount"] - x["patient_share"], 2)
    return {
        "patient_share": round(sum(x["patient_share"] for x in out), 2),
        "insurer_share": round(sum(x["insurer_share"] for x in out), 2),
        "lines": out,
    }


def calculate_insurance_line_split(
    line_amount: float,
    copay_pct: float,
    max_copay_cap: float | None = None,
    is_covered: bool = True,
) -> dict[str, float]:
    """Split a POS sale line into patient_share and insurer_share (INS-02)."""
    if not is_covered or line_amount <= 0:
        return {"patient_share": round(max(0.0, line_amount), 2), "insurer_share": 0.0}

    raw_patient = line_amount * (max(0.0, min(100.0, copay_pct)) / 100.0)
    patient_share = min(raw_patient, max_copay_cap) if (max_copay_cap is not None and max_copay_cap > 0) else raw_patient
    patient_share = round(min(line_amount, patient_share), 2)
    insurer_share = round(line_amount - patient_share, 2)
    return {"patient_share": patient_share, "insurer_share": insurer_share}


def export_egypt_tpa_batch_csv(claims: list[dict[str, Any]]) -> str:
    """Export Egyptian contracted insurer/TPA claims as a ready-to-submit CSV batch (INS-04)."""
    buf = io.StringIO()
    fields = [
        "claim_id",
        "claim_date",
        "insurer",
        "member_card_no",
        "patient_name",
        "pos_invoice",
        "approval_no",
        "gross_amount",
        "patient_share",
        "insurer_share",
        "status",
    ]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for c in claims:
        writer.writerow({k: sanitize_csv_cell(v) if isinstance(v := c.get(k, ""), str) else v for k in fields})
    return buf.getvalue()


def prepare_claim_resubmission(
    claim_record: dict[str, Any],
    correction_note: str,
    corrected_amount: float | None = None,
) -> dict[str, Any]:
    """Transition a rejected insurance claim to Resubmitted with audit note (INS-05)."""
    updated = dict(claim_record)
    updated["previous_rejection_reason"] = claim_record.get("rejection_reason", "")
    updated["correction_note"] = correction_note.strip()
    if corrected_amount is not None:
        updated["insurer_share"] = round(float(corrected_amount), 2)
    updated["resubmission_count"] = int(claim_record.get("resubmission_count") or 0) + 1
    updated["status"] = "Resubmitted"
    return updated


def list_active_contracts(company: str | None = None) -> list[dict[str, Any]]:
    """Return active Insurance Contracts for the till or Desk checkout."""
    import frappe

    require_till_or(STAFF_ROLES + CLAIM_ROLES)
    rows = frappe.get_all(
        "Insurance Contract",
        filters={"active": 1, "company": resolve_company(company)},
        fields=["name", "contract_code", "insurer_name", "policy_class", "copay_pct", "max_copay_cap", "credit_limit"],
        order_by="insurer_name asc",
    )
    rules: dict[str, list] = {}
    for f in frappe.get_all(
        "Insurance Formulary Item",
        filters={"parent": ["in", [r["name"] for r in rows] or [""]], "parenttype": "Insurance Contract"},
        fields=["parent", "item_code", "covered", "copay_override_pct", "requires_prior_auth"],
    ):
        rules.setdefault(f["parent"], []).append(f)
    return [
        {
            "name": r["name"],
            "contract_code": r.get("contract_code") or r["name"],
            "insurer_name": r.get("insurer_name") or "",
            "policy_class": r.get("policy_class") or "",
            "copay_pct": float(r.get("copay_pct") or 0),
            "max_copay_cap": float(r.get("max_copay_cap") or 0),
            "credit_limit": float(r.get("credit_limit") or 0),
            "formulary": _formulary_rows({"formulary_items": rules.get(r["name"])}),
        }
        for r in rows
    ]


def get_insurance_split(contract: str, lines_json: str | list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate per-line and total patient/insurer split for a saved Insurance Contract (INS-02)."""
    import frappe

    require_role(STAFF_ROLES + CLAIM_ROLES)
    doc = frappe.get_doc("Insurance Contract", contract)
    assert_company_access(str(doc.get("company") or ""))
    if not doc.get("active"):
        frappe.throw(f"Insurance Contract {contract} is not active.")
    lines = json.loads(lines_json) if isinstance(lines_json, str) else lines_json
    if any(not math.isfinite(a := float(line.get("amount") or 0)) or a < 0 for line in lines):
        frappe.throw("Every line needs an amount of 0 or more.")
    return {
        "contract": doc.name,
        "insurer_name": doc.get("insurer_name") or "",
        "copay_pct": float(str(doc.get("copay_pct") or 0)),
        "max_copay_cap": float(str(doc.get("max_copay_cap") or 0)),
        **contract_split(doc, lines),
    }


def export_tpa_batch(claim_names: str | list[str]) -> dict[str, Any]:
    """Load Insurance Claim records and export them as an Egypt TPA CSV batch (INS-04)."""
    import frappe
    from frappe.utils import nowdate
    from nexus_pharmacy.api.security import log_audit_event

    require_role(CLAIM_ROLES)
    names = json.loads(claim_names) if isinstance(claim_names, str) else list(claim_names or [])
    if not names or len(names) > 1000:
        frappe.throw("Select between 1 and 1000 Insurance Claims to export.")
    for company in set(frappe.get_all("Insurance Claim", filters={"name": ["in", names]}, pluck="company")):
        assert_company_access(company)

    rows = frappe.get_all(
        "Insurance Claim",
        filters={"name": ["in", names]},
        fields=[
            "name",
            "creation",
            "contract",
            "member_card_no",
            "patient",
            "pos_invoice",
            "approval_no",
            "patient_share",
            "insurer_share",
            "status",
        ],
        order_by="creation asc",
    )
    contracts = {
        c["name"]: c.get("insurer_name") or c["name"]
        for c in frappe.get_all("Insurance Contract", fields=["name", "insurer_name"])
    }
    claims_payload = []
    for r in rows:
        p_share = float(r.get("patient_share") or 0)
        i_share = float(r.get("insurer_share") or 0)
        claims_payload.append(
            {
                "claim_id": r["name"],
                "claim_date": str(r.get("creation") or "")[:10],
                "insurer": contracts.get(r.get("contract") or "", r.get("contract") or ""),
                "member_card_no": r.get("member_card_no") or "",
                "patient_name": r.get("patient") or "",
                "pos_invoice": r.get("pos_invoice") or "",
                "approval_no": r.get("approval_no") or "",
                "gross_amount": round(p_share + i_share, 2),
                "patient_share": round(p_share, 2),
                "insurer_share": round(i_share, 2),
                "status": r.get("status") or "",
            }
        )

    csv_text = export_egypt_tpa_batch_csv(claims_payload)
    log_audit_event(
        action="insurance_tpa_batch_exported",
        reference_doctype="Insurance Claim",
        reference_name=names[0],
        after_data={"count": len(claims_payload), "claims": names[:50]},
    )
    return {
        "filename": f"egypt-tpa-batch-{nowdate()}.csv",
        "count": len(claims_payload),
        "csv": csv_text,
    }


def resubmit_claim(
    claim_name: str,
    correction_note: str,
    corrected_amount: float | None = None,
) -> dict[str, Any]:
    """Resubmit a Rejected Insurance Claim with correction note and optional revised amount (INS-05)."""
    import frappe
    from frappe.utils import cint, flt
    from nexus_pharmacy.api.security import log_audit_event

    require_role(CLAIM_ROLES)
    if not (correction_note or "").strip():
        frappe.throw("A correction note is required to resubmit a claim.")

    doc = frappe.get_doc("Insurance Claim", claim_name, for_update=True)
    assert_company_access(str(doc.get("company") or ""))
    if doc.get("status") != "Rejected":
        frappe.throw(f"Only Rejected claims can be resubmitted (current status: {doc.get('status')}).")

    parsed_amount = float(corrected_amount) if corrected_amount not in (None, "") else None
    gross = flt(str(doc.get("insurer_share") or 0)) + flt(str(doc.get("patient_share") or 0))
    if parsed_amount is not None and not (math.isfinite(parsed_amount) and 0 < parsed_amount <= gross + 0.001):
        frappe.throw(f"The corrected amount must be above 0 and no more than the sale itself ({gross:.2f}).")
    updated = prepare_claim_resubmission(
        {
            "rejection_reason": doc.get("rejection_reason") or "",
            "insurer_share": flt(str(doc.get("insurer_share") or 0)),
            "resubmission_count": cint(str(doc.get("resubmission_count") or 0)),
        },
        correction_note,
        parsed_amount,
    )
    doc.set("status", updated["status"])
    doc.set("resubmission_count", updated["resubmission_count"])
    if parsed_amount is not None:
        doc.set("insurer_share", updated["insurer_share"])
        doc.set("patient_share", round(gross - updated["insurer_share"], 2))
    prev = str(doc.get("rejection_reason") or "").strip()
    note_line = f"[Resubmission #{updated['resubmission_count']}] {updated['correction_note']}"
    doc.set("rejection_reason", f"{prev}\n{note_line}".strip())
    doc.save(ignore_permissions=True)

    log_audit_event(
        action="insurance_claim_resubmitted",
        reference_doctype="Insurance Claim",
        reference_name=doc.name or "",
        after_data={
            "resubmission_count": updated["resubmission_count"],
            "insurer_share": doc.get("insurer_share"),
            "correction_note": updated["correction_note"],
        },
    )
    return {
        "claim": doc.name,
        "status": doc.get("status"),
        "resubmission_count": doc.get("resubmission_count"),
        "insurer_share": flt(str(doc.get("insurer_share") or 0)),
    }


def evaluate_formulary_coverage(
    item_code: str,
    formulary_rows: list[dict[str, Any]],
    default_copay_pct: float,
) -> dict[str, Any]:
    """Evaluate per-item formulary coverage, co-pay override, and prior-auth flag (INS-01)."""
    rule = next((r for r in formulary_rows if str(r.get("item_code")) == item_code), None)
    if not rule:
        return {"covered": True, "copay_pct": float(default_copay_pct), "requires_prior_auth": False}
    covered = bool(rule.get("covered", 1))
    override = rule.get("copay_override_pct")
    copay = float(override) if override not in (None, "") else float(default_copay_pct)
    return {
        "covered": covered,
        "copay_pct": copay if covered else 100.0,
        "requires_prior_auth": bool(rule.get("requires_prior_auth", 0)),
    }


def export_egypt_tpa_batch_html(claims: list[dict[str, Any]]) -> str:
    """Render formatted HTML TPA claim batch cover sheet for PDF export (INS-04)."""
    from html import escape

    rows_html = "".join(
        f"<tr><td>{escape(str(c.get('claim_id', '')))}</td><td>{escape(str(c.get('claim_date', '')))}</td>"
        f"<td>{escape(str(c.get('insurer', '')))}</td><td>{escape(str(c.get('member_card_no', '')))}</td>"
        f"<td>{escape(str(c.get('approval_no', '')))}</td><td>{float(c.get('gross_amount', 0)):.2f}</td>"
        f"<td>{float(c.get('patient_share', 0)):.2f}</td><td>{float(c.get('insurer_share', 0)):.2f}</td></tr>"
        for c in claims
    )
    total_ins = sum(float(c.get("insurer_share", 0)) for c in claims)
    return (
        "<!doctype html><html><head><meta charset='utf-8'/>"
        "<style>body{font-family:Arial,sans-serif;font-size:12px}table{width:100%;border-collapse:collapse}"
        "th,td{border:1px solid #ccc;padding:5px;text-align:left}</style></head><body>"
        f"<h1>Insurance / TPA Claims Submission Batch ({len(claims)} claims)</h1>"
        f"<p><strong>Total Insurer Receivable:</strong> {total_ins:.2f}</p>"
        "<table><tr><th>Claim</th><th>Date</th><th>Insurer</th><th>Card #</th><th>Approval #</th><th>Gross</th><th>Patient</th><th>Insurer</th></tr>"
        f"{rows_html}</table></body></html>"
    )


def export_tpa_batch_pdf(claim_names: str | list[str]) -> dict[str, Any]:
    """Export selected Insurance Claims as base64 PDF + HTML for Egypt TPA submission (INS-04)."""
    import base64
    from frappe.utils import nowdate

    csv_res = export_tpa_batch(claim_names)
    claims = list(csv.DictReader(io.StringIO(csv_res["csv"])))
    html = export_egypt_tpa_batch_html(claims)
    pdf_b64 = ""
    try:
        from frappe.utils.pdf import get_pdf

        pdf_b64 = base64.b64encode(get_pdf(html)).decode("ascii")
    except Exception:
        pdf_b64 = ""
    return {"filename": f"egypt-tpa-batch-{nowdate()}.pdf", "count": len(claims), "pdf_base64": pdf_b64, "html": html}


def export_tpa_batch_xlsx(claim_names: str | list[str]) -> dict[str, Any]:
    """Export selected Insurance Claims as base64 Excel (.xlsx) workbook for Egypt TPA submission (INS-04)."""
    import base64
    from frappe.utils import nowdate

    csv_res = export_tpa_batch(claim_names)
    rows = list(csv.reader(io.StringIO(csv_res["csv"])))
    xlsx_b64 = ""
    try:
        from frappe.utils.xlsxutils import make_xlsx

        xlsx_b64 = base64.b64encode(make_xlsx(rows, "TPA Claims").getvalue()).decode("ascii")
    except Exception:
        xlsx_b64 = ""
    return {"filename": f"egypt-tpa-batch-{nowdate()}.xlsx", "count": max(0, len(rows) - 1), "xlsx_base64": xlsx_b64}


def check_nphies_eligibility(
    company: str,
    member_id: str,
    payer_id: str,
    patient_name: str = "",
    patient_national_id: str = "",
    policy_number: str = "",
) -> dict[str, Any]:
    """Run an NPHIES HL7 FHIR R4 CoverageEligibilityRequest via saudi-service (INS-03)."""
    import frappe
    import requests

    require_role(STAFF_ROLES + CLAIM_ROLES)
    assert_company_access(company)
    if not str(member_id or "").strip() or not str(payer_id or "").strip():
        frappe.throw("The member number and the insurer are required.")
    license_no = str(frappe.db.get_value("Company", company, "pharmacy_license_no") or "")
    if not license_no:
        frappe.throw(f"Fill in the Pharmacy License No of {company} first.")
    payload = {
        "tenant_id": company,
        "provider_license": license_no,
        "insurer_id": payer_id,
        "member_card_no": member_id,
        "patient_national_id": patient_national_id,
        "policy_number": policy_number,
    }
    # Never "eligible" unless NPHIES said so: the pharmacy would be left with the bill.
    unknown = {"eligible": False, "status": "not_checked", "member_id": member_id, "payer_id": payer_id}
    try:
        resp = requests.post(f"{_saudi_url(company)}/api/v1/nphies/eligibility", json=payload, headers=service_headers(), timeout=12)
        if resp.ok:
            body = resp.json()
            return {**body, "eligible": body.get("eligible") is True}
        frappe.log_error(title="NPHIES eligibility refused", message=f"HTTP {resp.status_code}")
        return {**unknown, "detail": "The insurance service refused the request. Check the details, or call the insurer."}
    except (requests.RequestException, ValueError):
        frappe.log_error(title="NPHIES eligibility unreachable")
        return {**unknown, "detail": "The insurance service can't be reached. Call the insurer before giving credit."}


def _saudi_url(company: str) -> str:
    import os

    import frappe

    return validate_service_url(
        str(frappe.db.get_value("Company", company, "saudi_service_url") or os.getenv("SAUDI_SERVICE_URL", "http://saudi-service:8020"))
    )


def submit_nphies_claim(claim_name: str, use: str = "claim") -> dict[str, Any]:
    """Enqueue an NPHIES FHIR R4 Claim or Prior Authorization into Compliance Message Queue (INS-03)."""
    import frappe
    from nexus_pharmacy.api.pos import line_totals
    from nexus_pharmacy.api.security import log_audit_event

    require_role(CLAIM_ROLES)
    if use not in CLAIM_USES:
        frappe.throw(f"use must be one of {', '.join(CLAIM_USES)}.")
    claim = frappe.get_doc("Insurance Claim", claim_name, for_update=True)
    company = assert_company_access(str(claim.get("company") or ""))
    if claim.get("status") not in ("Draft", "Submitted", "Resubmitted"):
        frappe.throw(f"A claim that is {claim.get('status')} can't be sent.")
    sent = frappe.db.count(
        "Compliance Message Queue",
        {"message_type": "NPHIES", "reference_name": claim.name, "status": ["in", ["Pending", "Retry", "Accepted"]], "payload_json": ["like", f'%"claim_use": "{use}"%']},
    )
    if sent > int(str(claim.get("resubmission_count") or 0)):
        frappe.throw(f"Claim {claim.name} was already sent to NPHIES.")
    contract = frappe.get_doc("Insurance Contract", claim.get("contract"))
    invoice = frappe.get_doc("POS Invoice", claim.get("pos_invoice"))
    share = float(str(claim.get("insurer_share") or 0))
    split = contract_split(contract, line_totals(invoice))
    scale = share / split["insurer_share"] if split["insurer_share"] else 0.0
    items = []
    for row, part in zip(invoice.get("items") or [], split["lines"]):
        if part["insurer_share"] <= 0:
            continue
        items.append(
            {
                "item_code": row.item_code, "gtin": frappe.db.get_value("Item", row.item_code, "egs_gs1_item_code") or "",
                "description": row.item_name, "qty": float(row.qty), "unit_price": round(part["amount"] / float(row.qty or 1), 2),
                "insurer_share": round(part["insurer_share"] * scale, 2),
            }
        )
    if not items or share <= 0:
        frappe.throw(f"Claim {claim.name} has nothing the insurer pays for.")
    items[-1]["insurer_share"] = round(items[-1]["insurer_share"] + share - sum(i["insurer_share"] for i in items), 2)
    payload = {
        "tenant_id": company,
        "claim_ref": f"{claim.name}-{claim.get('resubmission_count') or 0}",
        "claim_use": use,
        "provider_license": str(frappe.db.get_value("Company", company, "pharmacy_license_no") or ""),
        "insurer_id": contract.get("payer_id") or contract.get("contract_code") or contract.name,
        "patient_national_id": str(frappe.db.get_value("Customer", claim.get("patient"), "national_id_optional") or ""),
        "member_card_no": claim.get("member_card_no") or "",
        "prescription_ref": invoice.get("prescription") or "",
        "items": items,
    }
    msg = frappe.get_doc(
        {
            "doctype": "Compliance Message Queue",
            "company": company,
            "country_pack": "Saudi Arabia",
            "message_type": "NPHIES",
            "reference_doctype": "Insurance Claim",
            "reference_name": claim.name,
            "payload_json": json.dumps(payload),
            "status": "Pending",
        }
    )
    msg.insert(ignore_permissions=True)
    if use == "preauthorization":
        frappe.db.set_value("Insurance Claim", claim.name, "prior_auth_status", "Requested")
    log_audit_event(action="nphies_claim_queued", reference_doctype="Insurance Claim", reference_name=claim.name or "", after_data={"use": use})
    return {"queued": True, "queue_id": msg.name, "claim": claim.name, "use": use}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        list_active_contracts = frappe.whitelist(methods=["POST"])(list_active_contracts)
        get_insurance_split = frappe.whitelist(methods=["POST"])(get_insurance_split)
        export_tpa_batch = frappe.whitelist(methods=["POST"])(export_tpa_batch)
        export_tpa_batch_pdf = frappe.whitelist(methods=["POST"])(export_tpa_batch_pdf)
        export_tpa_batch_xlsx = frappe.whitelist(methods=["POST"])(export_tpa_batch_xlsx)
        resubmit_claim = frappe.whitelist(methods=["POST"])(resubmit_claim)
        check_nphies_eligibility = frappe.whitelist(methods=["POST"])(check_nphies_eligibility)
        submit_nphies_claim = frappe.whitelist(methods=["POST"])(submit_nphies_claim)
except ImportError:
    pass
