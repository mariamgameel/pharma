"""Unit tests for Wave 3: Customer Web Storefront validation (APP-01..03) and German TSE routing (CMP-EU-03)."""

from __future__ import annotations

from nexus_pharmacy.api.pos import resolve_compliance_endpoint
from nexus_pharmacy.api.storefront import validate_storefront_order_payload


def test_storefront_order_validation():
    ok, err = validate_storefront_order_payload({})
    assert not ok and "phone" in (err or "").lower()

    ok, err = validate_storefront_order_payload({"phone": "01012345678"})
    assert not ok and "otc item" in (err or "").lower()

    ok, err = validate_storefront_order_payload(
        {"phone": "01012345678", "has_rx_upload": True, "fulfillment_mode": "delivery", "address": ""}
    )
    assert not ok and "address" in (err or "").lower()

    ok, err = validate_storefront_order_payload(
        {"phone": "01012345678", "has_rx_upload": True, "fulfillment_mode": "pickup"}
    )
    assert ok and err is None


def test_german_tse_compliance_endpoint_routing():
    url, kind = resolve_compliance_endpoint("German TSE", "http://eta:8010", "http://sa:8020", "http://eu:8040")
    assert url == "http://eu:8040/api/v1/eu/tse/sign"
    assert kind == "tse"
