"""Unit tests for Wave 1 MVP Closure: FEFO override (STK-02), Saudi/Germany VAT (ACC-04), Privacy DP-01/05/07."""

from __future__ import annotations

from nexus_pharmacy.api.privacy import (
    build_breach_notification_text,
    normalize_consent_channel,
    render_customer_data_html,
)
from nexus_pharmacy.doc_events.pos_invoice import check_fefo_override_needed
from nexus_pharmacy.nexus_pharmacy.report.germany_vat_summary.germany_vat_summary import (
    classify_germany_vat_line,
)
from nexus_pharmacy.nexus_pharmacy.report.saudi_vat_summary.saudi_vat_summary import (
    classify_saudi_vat_line,
)


def test_fefo_override_enforcement():
    ok, err = check_fefo_override_needed("BATCH-01", "BATCH-01", None)
    assert ok and err is None

    ok, err = check_fefo_override_needed("BATCH-02", "BATCH-01", "")
    assert not ok and "fefo_override_reason" in (err or "")

    ok, err = check_fefo_override_needed("BATCH-02", "BATCH-01", "Patient traveling 3 months")
    assert ok and err is None


def test_saudi_and_germany_vat_line_classification():
    cat_sa_std, vat_sa_std = classify_saudi_vat_line("Saudi 15% Standard VAT", 100.0)
    assert "15%" in cat_sa_std and vat_sa_std == 15.0

    cat_sa_zero, vat_sa_zero = classify_saudi_vat_line("Zero-Rated Qualifying Medicine 0%", 200.0)
    assert "0%" in cat_sa_zero and vat_sa_zero == 0.0

    cat_de_19, vat_de_19 = classify_germany_vat_line("DE Standard 19%", 100.0)
    assert "19%" in cat_de_19 and vat_de_19 == 19.0

    cat_de_7, vat_de_7 = classify_germany_vat_line("DE Reduced 7%", 100.0)
    assert "7%" in cat_de_7 and vat_de_7 == 7.0


def test_privacy_channel_normalization_dsar_html_and_breach_templates():
    assert normalize_consent_channel("POS Till") == "POS"
    assert normalize_consent_channel("Patient Portal") == "Web"
    assert normalize_consent_channel("Desk") == "Desk"

    html = render_customer_data_html(
        {
            "customer": {"name": "CUST-01", "customer_name": "Mona Hassan", "mobile_no": "***6789"},
            "consents": [{"purpose": "transactional", "status": "Granted", "channel": "POS", "wording_version": "v1.0"}],
            "invoices": [],
            "prescriptions": [],
        }
    )
    assert "Personal Data Export (DSAR)" in html
    assert "Mona Hassan" in html
    assert "transactional" in html

    draft = build_breach_notification_text(
        incident_name="PBI-0001",
        country_pack="Saudi Arabia",
        detected_at="2026-12-30 09:00:00",
        deadline_72h="2027-01-02 09:00:00",
        affected_records=42,
        summary="Unauthorized export attempt blocked",
        audience="authority",
        language="en",
    )
    assert "SDAIA" in draft["subject"]
    assert "72-Hour" in draft["subject"]
    assert "42" in draft["body"]
