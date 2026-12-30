"""Unit tests for Wave 2 features: Loyalty redemption (CUS-02), Messaging (POS-10/CUS-04/APP-04), Payment Gateways, DPIA (DP-10)."""

from __future__ import annotations

import hashlib
import hmac

from nexus_pharmacy.api.loyalty_family import calculate_loyalty_redemption
from nexus_pharmacy.api.messaging import normalize_e164_phone, process_inbound_whatsapp_message, send_whatsapp_ereceipt
from nexus_pharmacy.api.payment_gateways import (
    build_payment_intent_payload,
    create_online_payment_intent,
    verify_gateway_webhook_signature,
)
from nexus_pharmacy.api.pos import resolve_compliance_endpoint
from nexus_pharmacy.api.privacy import build_dpia_template


def test_loyalty_redemption_caps_at_available_points_and_total():
    res = calculate_loyalty_redemption(points_to_redeem=200, available_points=150, invoice_total=100.0)
    assert res["points_redeemed"] == 150.0
    assert res["discount_amount"] == 7.5
    assert res["remaining_points"] == 0.0

    capped = calculate_loyalty_redemption(points_to_redeem=5000, available_points=5000, invoice_total=25.0)
    assert capped["points_redeemed"] == 500.0
    assert capped["discount_amount"] == 25.0


def test_whatsapp_messaging_and_opt_out():
    assert normalize_e164_phone("01012345678") == "201012345678"
    receipt_res = send_whatsapp_ereceipt("01012345678", "POS-INV-001", 120.5, "EGP", "https://eta.gov.eg/qr/1")
    assert receipt_res["status"] == "sandbox_queued"
    assert receipt_res["recipient"] == "201012345678"

    opt_out = process_inbound_whatsapp_message("01012345678", "إلغاء")
    assert opt_out["action"] == "opt_out_recorded"

    med_block = process_inbound_whatsapp_message("01012345678", "what dosage should I take to treat fever?")
    assert med_block["handoff_to_pharmacist"] is True


def test_payment_gateway_adapters_and_hmac():
    paymob = build_payment_intent_payload("paymob", 150.25, "EGP", "ORD-1", "01012345678")
    assert paymob["amount_cents"] == 15025 and paymob["currency"] == "EGP"

    moyasar = create_online_payment_intent("moyasar", 99.0, "SAR", "ORD-2")
    assert moyasar["status"] == "sandbox_intent"
    assert moyasar["payload"]["amount"] == 9900

    raw = '{"reference_id":"ORD-1"}'
    secret = "test-secret"
    signed = hmac.new(secret.encode(), f"1000.{raw}".encode(), hashlib.sha256).hexdigest()
    sig = f"t=1000,v1={signed}"
    assert verify_gateway_webhook_signature("stripe", raw, sig, secret, now_ts=1010) is True
    assert verify_gateway_webhook_signature("stripe", raw, sig, secret, now_ts=5000) is False  # an old one replayed
    assert verify_gateway_webhook_signature("stripe", raw, sig, "", now_ts=1010) is False
    assert verify_gateway_webhook_signature("stripe", raw, "bad-sig", secret) is False


def test_eta_b2b_endpoint_routing_and_dpia_template():
    url, kind = resolve_compliance_endpoint("ETA e-Invoice", "http://eta:8010", "http://sa:8020", "http://eu:8040")
    assert url == "http://eta:8010/api/v1/eta/invoices/submit"
    assert kind == "eta_b2b"

    dpia = build_dpia_template("Demo Pharmacy", "Egypt")
    assert dpia["company"] == "Demo Pharmacy"
    assert len(dpia["sections"]) == 5
