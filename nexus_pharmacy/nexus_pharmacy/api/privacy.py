"""Data Protection & Privacy APIs (Egypt PDPL Law 151/2020, Saudi PDPL, EU GDPR — DP-01..DP-08)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from nexus_pharmacy.api.security import (
    MANAGEMENT_ROLES,
    STAFF_ROLES,
    TILL_CALLERS,
    acting_user,
    as_bool,
    assert_company_access,
    assert_phi_access,
    log_audit_event,
    mask_sensitive_value,
    permitted_companies,
    require_role,
)

CONSENT_PURPOSES = {
    "transactional": "consent_transactional",
    "refill_reminders": "consent_refill_reminders",
    "marketing": "consent_marketing",
    "ai_health_segments": "consent_ai_health_segments",
}

CONSENT_CHANNEL_ALIASES = {
    "POS": "POS",
    "POS Till": "POS",
    "Desk": "Desk",
    "Paper": "Paper",
    "Web": "Web",
    "Patient Portal": "Web",
    "App": "App",
    "WhatsApp": "WhatsApp",
}


def normalize_consent_channel(channel: str | None) -> str:
    """Map legacy/display channel labels to valid Customer Consent Select options."""
    cleaned = str(channel or "POS").strip()
    return CONSENT_CHANNEL_ALIASES.get(cleaned, "POS")


def build_anonymized_label(customer_id: str) -> str:
    """Generate a non-identifying pseudonym label (never leaks original customer name characters)."""
    digest = hashlib.sha256(customer_id.encode("utf-8")).hexdigest()[:10].upper()
    return f"ANONYMIZED-{digest}"


def record_customer_consent(
    customer: str,
    purpose: str,
    granted: bool,
    channel: str,
    wording_version: str,
    language: str = "ar",
) -> dict:
    """Record granular consent with wording version and timestamp (DP-01, DP-02)."""
    require_role(STAFF_ROLES)
    return _record_customer_consent_internal(customer, purpose, as_bool(granted), channel, wording_version, language)


def _record_customer_consent_internal(
    customer: str, purpose: str, granted: bool, channel: str, wording_version: str, language: str = "ar"
) -> dict:
    """The caller has checked who is asking: staff, a till, or the customer with a code sent to their phone."""
    import frappe
    from frappe.utils import now_datetime

    if purpose not in CONSENT_PURPOSES:
        frappe.throw(f"Unknown consent purpose: {purpose}")

    doc = frappe.get_doc(
        {
            "doctype": "Customer Consent",
            "customer": customer,
            "purpose": purpose,
            "status": "Granted" if granted else "Withdrawn",
            "channel": normalize_consent_channel(channel),
            "wording_version": wording_version,
            "language": language if language in ("ar", "en", "de") else "ar",
            "recorded_at": now_datetime(),
        }
    )
    doc.insert(ignore_permissions=True)

    frappe.db.set_value("Customer", customer, CONSENT_PURPOSES[purpose], 1 if granted else 0)
    log_audit_event(
        action="customer_consent_updated",
        reference_doctype="Customer Consent",
        reference_name=doc.name or "",
        after_data={"customer": customer, "purpose": purpose, "granted": granted},
    )
    return {"consent": doc.name or "", "status": doc.get("status")}


def export_customer_data(customer: str, include_unmasked: bool = False) -> dict:
    """Data Subject Right: Export customer's profile, consents, invoices, Rx, chronic & claims (DP-05, DP-08)."""
    import frappe

    assert_phi_access()
    include_unmasked = as_bool(include_unmasked)
    if include_unmasked:
        require_role(MANAGEMENT_ROLES)
    # Only the caller's own companies; None means all of them
    companies = permitted_companies(acting_user() or frappe.session.user)
    own = {"company": ["in", companies or [""]]} if companies is not None else {}
    cust = frappe.get_doc("Customer", customer)
    consents = frappe.get_all(
        "Customer Consent",
        filters={"customer": customer},
        fields=["name", "purpose", "status", "channel", "wording_version", "creation"],
    )
    invoices = frappe.get_all(
        "POS Invoice",
        filters={"customer": customer, "docstatus": 1, **own},
        fields=["name", "posting_date", "grand_total", "tax_authority_uuid"],
    )
    prescriptions = frappe.get_all(
        "Prescription",
        filters={"patient": customer, **own},
        fields=["name", "prescription_date", "prescriber_name", "status"],
    )
    chronic_profiles = frappe.get_all(
        "Customer Chronic Profile",
        filters={"customer": customer},
        fields=["name", "item_code", "refill_interval_days", "last_dispensed_date"],
    )
    delivery_orders = frappe.get_all(
        "Delivery Order",
        filters={"customer": customer, **own},
        fields=["name", "channel", "status", "cod_amount", "creation"],
    )
    insurance_claims = frappe.get_all(
        "Insurance Claim",
        filters={"patient": customer, **own},
        fields=["name", "contract", "status", "insurer_share", "patient_share"],
    )

    raw_mobile = str(cust.get("mobile_no") or "")
    raw_nid = str(cust.get("national_id_optional") or "")

    log_audit_event(
        action="customer_data_exported",
        reference_doctype="Customer",
        reference_name=customer,
        after_data={"include_unmasked": include_unmasked},
    )
    return {
        "customer": {
            "name": cust.name,
            "customer_name": cust.get("customer_name"),
            "mobile_no": raw_mobile if include_unmasked else mask_sensitive_value(raw_mobile),
            "national_id": raw_nid if include_unmasked else mask_sensitive_value(raw_nid),
            "email_id": cust.get("email_id"),
        },
        "consents": consents,
        "invoices": invoices,
        "prescriptions": prescriptions,
        "chronic_profiles": chronic_profiles,
        "delivery_orders": delivery_orders,
        "insurance_claims": insurance_claims,
    }


def anonymize_customer(customer: str, reason: str = "Data Subject Request") -> dict:
    """Anonymize PII across Customer, linked Contacts & Addresses while preserving legal tax/Rx records (DP-05, DP-06)."""
    import frappe

    person = require_role(MANAGEMENT_ROLES)
    if not frappe.db.exists("Customer", customer) or customer == "Walk-in Customer":
        frappe.throw(f"Customer {customer} can't be anonymized.")
    companies = permitted_companies(person)
    used = {
        str(c)
        for dt, field in (("POS Invoice", "customer"), ("Prescription", "patient"), ("Delivery Order", "customer"))
        for c in frappe.get_all(dt, filters={field: customer}, pluck="company", distinct=True)
        if c
    }
    if companies is not None and used - set(companies):
        frappe.throw("This customer also buys from another company. Ask someone who may see both.")
    return _anonymize_customer(customer, reason)


def _anonymize_customer(customer: str, reason: str) -> dict:
    import frappe

    anon_label = build_anonymized_label(customer)

    # 1. Scrub linked Contacts (prevents ERPNext read-only fetched fields from restoring mobile/email)
    linked_contacts = frappe.get_all(
        "Dynamic Link",
        filters={"link_doctype": "Customer", "link_name": customer, "parenttype": "Contact"},
        pluck="parent",
    )
    for contact_name in set(linked_contacts):
        frappe.db.set_value(
            "Contact",
            contact_name,
            {
                "first_name": anon_label,
                "middle_name": "",
                "last_name": "",
                "email_id": "",
                "phone": "",
                "mobile_no": "",
            },
        )
        frappe.db.delete("Contact Email", {"parent": contact_name})
        frappe.db.delete("Contact Phone", {"parent": contact_name})

    # 2. Scrub linked Addresses
    linked_addresses = frappe.get_all(
        "Dynamic Link",
        filters={"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"},
        pluck="parent",
    )
    for addr_name in set(linked_addresses):
        frappe.db.set_value(
            "Address",
            addr_name,
            {
                "address_title": anon_label,
                "address_line1": "REDACTED",
                "address_line2": "",
                "phone": "",
                "email_id": "",
            },
        )

    for order in frappe.get_all(
        "Delivery Order", filters={"customer": customer, "status": ["in", ["Delivered", "Cancelled"]]}, pluck="name"
    ):
        frappe.db.set_value("Delivery Order", order, {"contact_phone": "", "delivery_address": "REDACTED", "customer_note": "", "received_by": ""})

    # 3. Scrub Customer record (tax, controlled register & Rx remain legally retained)
    frappe.db.set_value(
        "Customer",
        customer,
        {
            "customer_name": anon_label,
            "mobile_no": "",
            "email_id": "",
            "national_id_optional": "",
            "consent_transactional": 0,
            "consent_refill_reminders": 0,
            "consent_marketing": 0,
            "consent_ai_health_segments": 0,
            "is_anonymized": 1,
        },
    )
    log_audit_event(
        action="customer_anonymized",
        reference_doctype="Customer",
        reference_name=customer,
        after_data={
            "reason": reason,
            "contacts_scrubbed": len(set(linked_contacts)),
            "addresses_scrubbed": len(set(linked_addresses)),
            "legal_records_retained": True,
        },
    )
    return {
        "customer": customer,
        "anonymized": True,
        "anonymized_label": anon_label,
        "contacts_scrubbed": len(set(linked_contacts)),
        "addresses_scrubbed": len(set(linked_addresses)),
    }


def check_breach_deadlines():
    """Hourly scheduler checking open breaches approaching the 72-hour regulatory notification deadline (DP-07)."""
    import frappe
    from frappe.utils import get_datetime, now_datetime
    from nexus_pharmacy.api.notifications import send_role_notification

    open_breaches = frappe.get_all(
        "Privacy Breach Incident",
        filters={"status": ["in", ["Detected", "Investigating"]]},
        fields=["name", "detected_at", "deadline_72h"],
    )
    # Use site-local Frappe datetime consistently (fixes naive local vs UTC timezone skew)
    now = now_datetime()
    for breach in open_breaches:
        raw_deadline = breach.get("deadline_72h")
        if not raw_deadline:
            continue
        deadline = raw_deadline if isinstance(raw_deadline, datetime) else get_datetime(raw_deadline)
        if deadline is None:
            # get_datetime() returns None for empty/unparseable values
            continue
        if deadline.tzinfo is not None and now.tzinfo is None:
            deadline = deadline.replace(tzinfo=None)
        if deadline - now <= timedelta(hours=24):
            hours_left = max(0.0, round((deadline - now).total_seconds() / 3600.0, 1))
            send_role_notification(
                event_type="breach_deadline_warning",
                subject=f"URGENT: 72h Privacy Breach Deadline ({breach['name']} — {hours_left}h left)",
                message=f"Breach {breach['name']} must be reported to the Data Protection Authority before {deadline}.",
                reference_doctype="Privacy Breach Incident",
                reference_name=breach["name"],
            )


def sync_customer_consents(payload_json: str | dict) -> dict:
    """Sync offline-captured customer consent choices from a till (DP-01, DP-02)."""
    import json
    import frappe
    from nexus_pharmacy.api.pos import resolve_till_customer

    frappe.only_for(list(TILL_CALLERS))
    payload = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    customer = resolve_till_customer(payload.get("customer_name"), payload.get("customer_phone"))
    consents = payload.get("consents") or {}
    channel = normalize_consent_channel(payload.get("channel") or "POS")
    wording_version = str(payload.get("wording_version") or "v1.0")
    language = str(payload.get("language") or "ar")
    if customer == "Walk-in Customer":
        frappe.throw("Consent needs a named customer.")

    recorded = []
    for purpose, granted in consents.items():
        if purpose in CONSENT_PURPOSES:
            res = _record_customer_consent_internal(
                customer=customer,
                purpose=purpose,
                granted=as_bool(granted),
                channel=channel,
                wording_version=wording_version,
                language=language,
            )
            recorded.append({"purpose": purpose, **res})
    return {"customer": customer, "recorded": recorded}


def render_customer_data_html(data: dict) -> str:
    """Render a clean bilingual-ready HTML DSAR report for PDF export (DP-05)."""
    from html import escape

    c = data.get("customer") or {}
    consent_rows = "".join(
        f"<tr><td>{escape(str(r.get('purpose') or ''))}</td><td>{escape(str(r.get('status') or ''))}</td>"
        f"<td>{escape(str(r.get('channel') or ''))}</td><td>{escape(str(r.get('wording_version') or ''))}</td></tr>"
        for r in data.get("consents") or []
    ) or "<tr><td colspan='4'>None</td></tr>"
    inv_rows = "".join(
        f"<tr><td>{escape(str(r.get('name') or ''))}</td><td>{escape(str(r.get('posting_date') or ''))}</td>"
        f"<td>{escape(str(r.get('grand_total') or 0))}</td><td>{escape(str(r.get('tax_authority_uuid') or ''))}</td></tr>"
        for r in data.get("invoices") or []
    ) or "<tr><td colspan='4'>None</td></tr>"
    rx_rows = "".join(
        f"<tr><td>{escape(str(r.get('name') or ''))}</td><td>{escape(str(r.get('prescription_date') or ''))}</td>"
        f"<td>{escape(str(r.get('prescriber_name') or ''))}</td><td>{escape(str(r.get('status') or ''))}</td></tr>"
        for r in data.get("prescriptions") or []
    ) or "<tr><td colspan='4'>None</td></tr>"

    return (
        "<!doctype html><html><head><meta charset='utf-8'/>"
        "<style>body{font-family:Arial,sans-serif;font-size:12px;color:#111}h1,h2{margin:12px 0 6px}"
        "table{width:100%;border-collapse:collapse;margin-bottom:12px}th,td{border:1px solid #ccc;padding:5px;text-align:left}</style>"
        "</head><body>"
        f"<h1>Personal Data Export (DSAR) — {escape(str(c.get('customer_name') or c.get('name') or ''))}</h1>"
        f"<p><strong>ID:</strong> {escape(str(c.get('name') or ''))} | "
        f"<strong>Phone:</strong> {escape(str(c.get('mobile_no') or ''))} | "
        f"<strong>National ID:</strong> {escape(str(c.get('national_id') or ''))} | "
        f"<strong>Email:</strong> {escape(str(c.get('email_id') or ''))}</p>"
        "<h2>Consents</h2><table><tr><th>Purpose</th><th>Status</th><th>Channel</th><th>Version</th></tr>"
        f"{consent_rows}</table>"
        "<h2>Invoices</h2><table><tr><th>Invoice</th><th>Date</th><th>Total</th><th>Tax UUID</th></tr>"
        f"{inv_rows}</table>"
        "<h2>Prescriptions</h2><table><tr><th>Rx</th><th>Date</th><th>Prescriber</th><th>Status</th></tr>"
        f"{rx_rows}</table>"
        "</body></html>"
    )


def export_customer_data_pdf(customer: str, include_unmasked: bool = False) -> dict:
    """Export customer personal data as base64 PDF (plus HTML fallback) for DP-05."""
    import base64

    data = export_customer_data(customer=customer, include_unmasked=include_unmasked)
    html = render_customer_data_html(data)
    pdf_b64 = ""
    try:
        from frappe.utils.pdf import get_pdf

        pdf_bytes = get_pdf(html)
        pdf_b64 = base64.b64encode(pdf_bytes).decode("ascii")
    except Exception:
        pdf_b64 = ""
    return {
        "filename": f"{customer}-personal-data.pdf",
        "pdf_base64": pdf_b64,
        "html": html,
    }


DEFAULT_RETENTION_YEARS = {
    ("Egypt", "Customer PII"): 3,
    ("Egypt", "Tax Document"): 5,
    ("Egypt", "Prescription"): 5,
    ("Egypt", "Controlled Drug Register"): 10,
    ("Saudi Arabia", "Customer PII"): 3,
    ("Saudi Arabia", "Tax Document"): 6,
    ("Saudi Arabia", "Prescription"): 5,
    ("Saudi Arabia", "Controlled Drug Register"): 10,
    ("Germany", "Customer PII"): 3,
    ("Germany", "Tax Document"): 8,
    ("Germany", "Prescription"): 10,
    ("Germany", "Controlled Drug Register"): 10,
}


def enforce_data_retention() -> dict:
    """Daily scheduler enforcing Data Retention Policy auto-anonymization for inactive Customer PII (DP-06).

    A policy only touches customers of companies in its own country. Someone who also buys elsewhere is kept for the
    longest period that applies, and someone never seen in any company is left for a person to decide about.
    """
    import frappe
    from frappe.utils import add_years, nowdate

    policies = frappe.get_all(
        "Data Retention Policy",
        filters={"record_type": "Customer PII", "auto_anonymize_enabled": 1},
        fields=["country_pack", "retention_years"],
    )
    legal_minimum = {pack: years for (pack, kind), years in DEFAULT_RETENTION_YEARS.items() if kind == "Customer PII"}
    years_for = {p["country_pack"]: max(1, int(p.get("retention_years") or legal_minimum.get(p["country_pack"], 3))) for p in policies}
    longest = max([*years_for.values(), *legal_minimum.values()])
    anonymized_count = 0
    for pack, years in years_for.items():
        companies = tuple(frappe.get_all("Company", filters={"country_pack": pack}, pluck="name"))
        if not companies:
            continue
        cutoff = add_years(nowdate(), -years)
        stale_customers = frappe.db.sql(
            """
            SELECT c.name
            FROM `tabCustomer` c
            WHERE COALESCE(c.is_anonymized, 0) = 0
              AND c.name != 'Walk-in Customer'
              AND c.modified < %(cutoff)s
              AND EXISTS (SELECT 1 FROM `tabPOS Invoice` p WHERE p.customer = c.name AND p.company IN %(own)s)
              AND NOT EXISTS (
                  SELECT 1 FROM `tabPOS Invoice` p WHERE p.customer = c.name
                  AND p.posting_date >= IF(p.company IN %(own)s, %(cutoff)s, %(longest)s)
              )
              AND NOT EXISTS (
                  SELECT 1 FROM `tabSales Invoice` s WHERE s.customer = c.name
                  AND (s.posting_date >= IF(s.company IN %(own)s, %(cutoff)s, %(longest)s) OR ABS(s.outstanding_amount) > 0.01)
              )
              AND NOT EXISTS (
                  SELECT 1 FROM `tabPrescription` r WHERE r.patient = c.name
                  AND r.creation >= IF(r.company IN %(own)s, %(cutoff)s, %(longest)s)
              )
              AND NOT EXISTS (
                  SELECT 1 FROM `tabDelivery Order` d WHERE d.customer = c.name
                  AND (d.creation >= %(cutoff)s OR d.status NOT IN ('Delivered', 'Cancelled'))
              )
              AND NOT EXISTS (
                  SELECT 1 FROM `tabInsurance Claim` i WHERE i.patient = c.name AND i.status NOT IN ('Paid', 'Cancelled')
              )
            LIMIT 100
            """,
            {"cutoff": cutoff, "longest": add_years(nowdate(), -longest), "own": companies},
            pluck="name",
        )
        for cust_name in stale_customers:
            _anonymize_customer(cust_name, reason=f"Auto-retention policy ({pack} {years}y)")
            anonymized_count += 1
    return {"policies_checked": len(policies), "anonymized": anonymized_count}


def build_breach_notification_text(
    incident_name: str,
    country_pack: str,
    detected_at: str,
    deadline_72h: str,
    affected_records: int,
    summary: str,
    audience: str = "authority",
    language: str = "ar",
) -> dict:
    """Pure-Python generator for 72-hour regulatory and data-subject breach notification drafts (DP-07)."""
    authority_map = {
        "Egypt": ("مركز حماية البيانات الشخصية (PDPC)", "Egypt Personal Data Protection Center (PDPC)"),
        "Saudi Arabia": ("الهيئة السعودية للبيانات والذكاء الاصطناعي (SDAIA)", "Saudi Data & AI Authority (SDAIA)"),
        "Germany": ("Landesdatenschutzbeauftragte (GDPR Art. 33/34)", "Supervisory Data Protection Authority (GDPR Art. 33/34)"),
    }
    auth_ar, auth_en = authority_map.get(country_pack, authority_map["Egypt"])

    if audience == "data_subjects":
        if language == "ar":
            subject = f"إشعار هام بخصوص حماية بياناتك الشخصية — مرجع {incident_name}"
            body = (
                f"عميلنا العزيز،\n\n"
                f"نحيطكم علماً برصد حادث أمني محتمل بتاريخ {detected_at} قد يؤثر على بيانات بعض العملاء.\n"
                f"ملخص الحادث: {summary or 'قيد التحقيق الفني'}\n"
                f"الإجراءات المتخذة: تم عزل الأنظمة المتأثرة وإبلاغ الجهة المختصة ({auth_ar}).\n"
                f"للاستفسار أو ممارسة حقوقك في حماية البيانات، يرجى التواصل مع مسؤول حماية البيانات بالصيدلية."
            )
        else:
            subject = f"Important Personal Data Security Notice — Ref {incident_name}"
            body = (
                f"Dear Customer,\n\n"
                f"We are writing to inform you of a security incident detected on {detected_at} that may involve personal data.\n"
                f"Summary: {summary or 'Under active investigation'}\n"
                f"Actions taken: Affected systems have been contained and {auth_en} has been notified.\n"
                f"Please contact our Data Protection Officer with any questions or to exercise your data rights."
            )
    else:
        if language == "ar":
            subject = f"إخطار حادث خرق بيانات شخصية خلال 72 ساعة — {incident_name} ({auth_ar})"
            body = (
                f"السادة / {auth_ar}\n\n"
                f"رقم الحادث: {incident_name}\n"
                f"تاريخ الاكتشاف: {detected_at}\n"
                f"الموعد النهائي (72 ساعة): {deadline_72h}\n"
                f"التقدير الأولي للسجلات المتأثرة: {affected_records}\n"
                f"ملخص الحادث والإجراءات التصحيحية: {summary or 'جاري استكمال التقييم الفني وإجراءات الاحتواء.'}"
            )
        else:
            subject = f"72-Hour Personal Data Breach Notification — {incident_name} ({auth_en})"
            body = (
                f"To: {auth_en}\n\n"
                f"Incident ID: {incident_name}\n"
                f"Detected At: {detected_at}\n"
                f"72-Hour Statutory Deadline: {deadline_72h}\n"
                f"Estimated Affected Records: {affected_records}\n"
                f"Summary & Containment Measures: {summary or 'Technical containment and impact assessment underway.'}"
            )
    return {"subject": subject, "body": body, "audience": audience, "country_pack": country_pack}


def generate_breach_notification_draft(
    incident_name: str,
    audience: str = "authority",
    language: str = "ar",
) -> dict:
    """Whitelisted generator for PDPC / SDAIA / GDPR breach notification drafts (DP-07)."""
    import frappe

    require_role(MANAGEMENT_ROLES)
    doc = frappe.get_doc("Privacy Breach Incident", incident_name)
    assert_company_access(str(doc.get("company") or ""))
    country_pack = str(frappe.db.get_value("Company", doc.get("company"), "country_pack") or "Egypt")
    return build_breach_notification_text(
        incident_name=doc.name or incident_name,
        country_pack=country_pack,
        detected_at=str(doc.get("detected_at") or ""),
        deadline_72h=str(doc.get("deadline_72h") or ""),
        affected_records=int(doc.get("affected_records_estimate") or 0),
        summary=str(doc.get("summary") or doc.get("description") or ""),
        audience=audience,
        language=language,
    )


def build_dpia_template(company: str, country_pack: str = "Egypt") -> dict:
    """Generate a structured Data Protection Impact Assessment (DPIA) template for a tenant (DP-10)."""
    return {
        "company": company,
        "country_pack": country_pack,
        "sections": [
            {"id": "1", "title": "Systematic Description of Processing", "prompt": "Describe POS dispensing, Rx archiving, chronic refill reminders, and AI analytics scope."},
            {"id": "2", "title": "Necessity & Proportionality", "prompt": "Document legal basis (Explicit Consent / Legal Obligation), data minimization, and retention limits."},
            {"id": "3", "title": "Risks to Data Subjects", "prompt": "Assess unauthorized PHI access, cross-border transfer, and accidental health-based marketing."},
            {"id": "4", "title": "Safeguards & Technical Controls", "prompt": "PHI RBAC (ROLE-03), field masking (DP-08), pseudonymized analytics (DP-09), AES-256 & 72h breach workflow (DP-07)."},
            {"id": "5", "title": "DPO / Legal Sign-Off", "prompt": "Record DPO review date, residual risk rating, and approval signature."},
        ],
    }


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        record_customer_consent = frappe.whitelist(methods=["POST"])(record_customer_consent)
        export_customer_data = frappe.whitelist(methods=["POST"])(export_customer_data)
        export_customer_data_pdf = frappe.whitelist(methods=["POST"])(export_customer_data_pdf)
        anonymize_customer = frappe.whitelist(methods=["POST"])(anonymize_customer)
        sync_customer_consents = frappe.whitelist(methods=["POST"])(sync_customer_consents)
        generate_breach_notification_draft = frappe.whitelist(methods=["POST"])(generate_breach_notification_draft)
        build_dpia_template = frappe.whitelist(methods=["POST"])(build_dpia_template)
except ImportError:
    pass
