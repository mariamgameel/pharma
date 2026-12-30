"""The management screens, outside systems and AI figures. Their SQL runs against the real table definitions."""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
from datetime import date
from unittest import mock

import pytest

from nexus_pharmacy.api import alerts, dashboard, insights, integrations, office, payment_gateways, security
from nexus_pharmacy.doc_events import audit, sales_invoice
from nexus_pharmacy.tests.schema_db import AVAILABLE, Db

T = date(2026, 12, 30)


class Refused(Exception):
    pass


def refuse(message="", *args, **kwargs):
    raise Refused(message)


@pytest.fixture
def frappe():
    f = mock.MagicMock()
    f.throw.side_effect = refuse
    f.session.user = "owner@example.com"
    f.get_roles.return_value = ["Pharmacy Owner", "Branch Manager"]
    f.get_request_header.return_value = None
    f.get_all.return_value = []
    f.PermissionError = f.AuthenticationError = Refused
    utils = mock.MagicMock()
    utils.getdate = lambda v=None: T if v is None else v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    utils.nowdate.return_value = str(T)
    with mock.patch.dict(sys.modules, {"frappe": f, "frappe.utils": utils}), mock.patch.object(security, "log_audit_event"), mock.patch.object(office, "log_audit_event"), mock.patch.object(
        integrations, "log_audit_event"
    ), mock.patch.object(alerts, "log_audit_event"):
        yield f


@pytest.fixture(scope="module")
def db():
    if not AVAILABLE:
        pytest.skip("needs the frappe and erpnext source folders")
    d = Db()
    d.add("Item", name="PAN", item_name="Panadol", item_group="Baby care", dosage_form="Cosmetic", is_stock_item=1, modified="2026-12-01 10:00:00")
    d.add("Warehouse", name="Shop", company="C", is_group=0, disabled=0)
    d.add("Batch", name="B1", item="PAN", expiry_date="2027-05-01")
    d.add("Bin", name="b1", item_code="PAN", warehouse="Shop", actual_qty=7, modified="2026-12-02 10:00:00")
    d.add("Serial and Batch Bundle", name="SB1", item_code="PAN", docstatus=1, is_cancelled=0, company="C", voucher_type="Purchase Receipt")
    d.add("Serial and Batch Entry", parent="SB1", batch_no="B1", warehouse="Shop", qty=7)
    for n, (day, who, status, ret, total) in enumerate([("2026-12-29", "Omar", 1, 0, 100), ("2026-12-10", "Omar", 1, 0, 50), ("2026-12-29", "Omar", 2, 0, 40), ("2026-12-29", "Sara", 1, 1, -30)]):
        d.add("POS Invoice", name=f"S{n}", docstatus=status, company="C", customer="Mona", posting_date=day, posting_time="10:00:00", branch_warehouse="Shop", till_cashier=who, is_return=ret,
              base_net_total=total, base_grand_total=total, base_discount_amount=5, modified=f"{day} 10:00:00", owner="till")
        d.add("POS Invoice Item", parent=f"S{n}", item_code="PAN", stock_qty=total / 10, base_net_amount=total)
    d.add("Supplier", name="Ibn", supplier_name="Ibn Sina", disabled=0)
    d.add("Purchase Invoice", name="P1", docstatus=1, company="C", supplier="Ibn", posting_date="2026-10-01", due_date="2026-11-01", outstanding_amount=70)
    d.add("Purchase Receipt", name="R1", docstatus=1, company="C", supplier="Ibn", posting_date="2026-10-01")
    d.add("Purchase Receipt Item", parent="R1", item_code="PAN", rate=5)
    d.add("Item Price", item_code="PAN", supplier="Ibn", buying=1, price_list_rate=6)
    for acc, root, kind in (("Sales", "Income", ""), ("Rent", "Expense", ""), ("Cash", "Asset", "Cash"), ("Capital", "Equity", ""), ("VAT", "Liability", "Tax")):
        d.add("Account", name=acc, root_type=root, account_type=kind)
    for day, acc, debit, credit in (("2026-01-01", "Cash", 1000, 0), ("2026-01-01", "Capital", 0, 1000), ("2026-12-05", "Cash", 114, 0), ("2026-12-05", "Sales", 0, 100), ("2026-12-05", "VAT", 0, 14),
                                    ("2026-12-06", "Rent", 30, 0), ("2026-12-06", "Cash", 0, 30)):
        d.add("GL Entry", company="C", posting_date=day, account=acc, debit=debit, credit=credit, is_cancelled=0, voucher_type="Journal Entry")
    d.add("GL Entry", company="C", posting_date="2026-10-01", party_type="Supplier", party="Ibn", credit=70, debit=0, is_cancelled=0, account="X")
    d.add("Insurance Contract", name="K", insurer_name="MetLife")
    d.add("Insurance Claim", name="C1", company="C", contract="K", status="Submitted", insurer_share=80, creation="2026-12-29 10:00:00")
    d.add("Delivery Order", name="D1", company="C", status="New", creation="2026-12-29 10:00:00", modified="2026-12-29 10:00:00")
    return d


def test_every_statement_runs_on_the_real_tables(db):
    p = {"company": "C", "today": T, "branch": None, "from_date": "2026-12-01", "to_date": T, "cost_center": None, "supplier": "Ibn", "status": None, "item": "PAN", "customer": "Mona",
         "year_ago": "2025-12-30", "month_ago": "2026-11-30", "since": "2026-01-01 00:00:00", "size": 10, "skip": 0, "day": "2026-12-29"}
    for module in (office, insights, integrations):
        for name, sql in vars(module).items():
            if name.isupper() and isinstance(sql, str) and sql.lstrip().startswith("SELECT"):
                assert isinstance(db.sql(sql, p, as_dict=True), list), name
    for kind, sql in integrations.PUBLIC_SQL.items():
        rows = db.sql(sql, p, as_dict=True)
        assert rows and "customer" not in rows[0], kind


def test_accounts_add_up(frappe, db):
    frappe.db.sql.side_effect = db.sql
    f = office.get_financials("C", "2026-12-01", "2026-12-31")
    assert (f["totals"]["income"], f["totals"]["expense"], f["net_profit"]) == (100, 30, 70)
    assert (f["totals"]["asset"], f["totals"]["liability"], f["totals"]["equity"]) == (1084, 14, 1000)
    assert f["difference"] == 0
    assert f["vat"]["due"] == 14


def test_suppliers_and_ledger(frappe, db):
    frappe.db.sql.side_effect = db.sql
    assert office.list_suppliers("C")[0]["overdue"] == 70
    assert office.get_supplier_ledger("C", "Ibn")[-1]["balance"] == 70
    assert office.order_line_terms(25, 10, 5, 10, 1) == {"rate": 9.5, "bonus_qty": 2.0}
    assert office.order_line_terms(25, 10, 0, 0, 0)["bonus_qty"] == 0


def claim(**k):
    values = {"name": "C1", "company": "C", "status": "Submitted", "insurer_share": 80, **k}
    doc = mock.MagicMock()
    doc.name, doc.get.side_effect = values["name"], values.get
    return doc


def test_insurer_payments(frappe):
    frappe.db.get_value.return_value = "Bank - C"
    frappe.get_doc.return_value = claim()
    pay = lambda amount, **k: office.match_claim_payment("C", "TT-1", [{"claim": "C1", "amount": amount}], k.get("mode", "Bank"))
    assert pay(75)["short"] == [{"claim": "C1", "short_by": 5}]
    for wrong in (lambda: pay(81), lambda: pay("nan"), lambda: pay(-1), lambda: pay(5, mode="Insurance Share")):
        with pytest.raises(Refused):
            wrong()
    with pytest.raises(Refused):
        office.match_claim_payment("C", "TT-1", [{"claim": "C1", "amount": 1}] * 2, "Bank")
    frappe.get_doc.return_value = claim(status="Paid")
    with pytest.raises(Refused):
        pay(10)
    with pytest.raises(Refused):
        office.decide_claim("C1", "Approved")
    frappe.get_doc.return_value = claim()
    with pytest.raises(Refused):
        office.decide_claim("C1", "Rejected")  # no reason


def test_settings_a_tenant_may_not_change_are_ignored(frappe):
    assert office.save_settings("C", {"subscription_plan": "Enterprise", "ai_analytics_addon": 1, "country_pack": "Germany"}) == {"saved": []}
    frappe.db.set_value.assert_not_called()
    assert office.save_settings("C", {"arabic_digits": "true", "owner_alert_channel": "SMS"})["saved"] == ["arabic_digits", "owner_alert_channel"]
    with pytest.raises(Refused):
        office.save_settings("C", {"owner_alert_channel": "Pigeon"})


def test_masked_numbers_are_not_saved_over_the_real_ones(frappe):
    frappe.db.get_value.return_value = {"customer_name": "Mona"}
    office.save_customer_details("C", "Mona", {"national_id": "**********1234", "address": "Nasr City"})
    assert frappe.db.set_value.call_args.args[2] == {"delivery_address_text": "Nasr City"}


def test_customer_facts_hold_no_identity_and_need_consent(db):
    rows = db.sql(insights.CUSTOMER_FACTS, {"company": "C", "year_ago": "2025-12-30", "branch": None}, as_dict=True)
    facts = insights.customer_facts(rows, {"Mona": {"consent_ai_health_segments": 0}}, {"Mona": 3}, T)[0]
    assert "Mona" not in json.dumps(facts) and facts["chronic_rx_repeat_count"] == 0
    assert facts["visits_12m"] == 2 and facts["spend_12m"] == 150 and facts["usual_interval_days"] == 19 and facts["cosmetics_share"] == 1 and facts["has_baby_items"]
    assert insights.customer_facts(rows, {"Mona": {"consent_ai_health_segments": 1}}, {"Mona": 3}, T)[0]["chronic_rx_repeat_count"] == 3
    omar = next(r for r in db.sql(insights.SHIFT_FACTS, {"company": "C", "month_ago": "2026-12-20", "branch": None}, as_dict=True) if r["cashier"] == "Omar")
    assert omar["voids_and_discounts"] == 45  # the void of 40 and the discount of 5 on the sale


def test_ai_is_not_asked_without_the_addon(frappe):
    frappe.db.get_value.return_value = {"ai_analytics_addon": 0}
    with mock.patch("requests.post") as post:
        assert insights.get_ai_service_analytics("C")["addon"] is False
    post.assert_not_called()


# Public API and webhooks
def test_public_api_needs_a_key_with_the_right_scope(frappe):
    frappe.db.get_value.return_value = None
    with mock.patch.object(integrations, "too_many", return_value=False):
        with pytest.raises(Refused):
            integrations._api_company("stock")
        frappe.db.get_value.return_value = {"name": "k", "company": "C", "scopes": "items,stock"}
        assert integrations._api_company("stock") == "C"
        with pytest.raises(Refused):
            integrations._api_company("sales")


@pytest.mark.parametrize(
    ("url", "address", "ok"),
    [
        ("https://shop.example.com/hook", "93.184.216.34", True), ("http://shop.example.com", "93.184.216.34", False), ("https://inside.example.com", "10.0.0.5", False),
        ("https://meta.example.com", "169.254.169.254", False), ("https://me.example.com", "127.0.0.1", False), ("https://x.example.com:8000", "93.184.216.34", False),
        ("https://u:p@x.example.com", "93.184.216.34", False),
    ],
)
def test_webhooks_only_reach_the_internet(url, address, ok):
    with mock.patch.object(integrations.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (address, 443))]):
        assert integrations.public_address(url) is ok


def test_push_only_goes_to_browsers_push_services():
    assert alerts._push_address("https://fcm.googleapis.com/fcm/send/x")
    for bad in ("https://evil.example.com/x", "http://fcm.googleapis.com/x", "https://googleapis.com.evil.com/x", "https://fcm.googleapis.com:8080/x"):
        assert not alerts._push_address(bad)


def test_support_needs_consent_that_still_counts(frappe):
    frappe.session.user = "support@example.com"
    frappe.local.request.path = "/api/resource/Customer"
    frappe.get_roles.return_value = [integrations.SUPPORT_ROLE]
    with pytest.raises(Refused):
        integrations.check_support_access()
    frappe.get_roles.return_value = ["Branch Manager"]
    integrations.check_support_access()  # everyone else is untouched


# Payments
def test_fawry_and_tap_notifications():
    body = {"fawryRefNumber": "9", "merchantRefNumber": "DO-1", "paymentAmount": 50, "orderAmount": 50.0, "orderStatus": "PAID", "paymentMethod": "CARD"}
    body["messageSignature"] = hashlib.sha256(b"9DO-150.0050.00PAIDCARDkey").hexdigest()
    check = payment_gateways.verify_gateway_webhook_signature
    assert check("fawry", json.dumps(body), "", "key") and not check("fawry", json.dumps({**body, "orderAmount": 5}), "", "key")
    assert payment_gateways.paid_amount("fawry", body) == {"order": "DO-1", "minor": 5000, "currency": "EGP", "payment": "9"}
    tap = {"id": "chg", "amount": 20.5, "currency": "SAR", "status": "CAPTURED", "reference": {"gateway": "g", "payment": "p", "order": "DO-2"}, "transaction": {"created": "1"}}
    text = "x_idchgx_amount20.50x_currencySARx_gateway_referencegx_payment_referencepx_statusCAPTUREDx_created1"
    assert check("tap", json.dumps(tap), hmac.new(b"key", text.encode(), hashlib.sha256).hexdigest(), "key") and not check("tap", json.dumps(tap), "", "key")
    assert payment_gateways.paid_amount("tap", tap)["minor"] == 2050


@pytest.mark.parametrize("gateway", payment_gateways.SUPPORTED_GATEWAYS)
def test_gateways_open_their_own_page(gateway, monkeypatch):
    monkeypatch.setenv(payment_gateways.GATEWAY_KEYS[gateway], "key")
    monkeypatch.setenv("SHOP_URL", "https://shop.example.com")
    monkeypatch.setenv("PUBLIC_API_URL", "https://api.example.com")
    answer = mock.MagicMock(text='"https://pay.example.com"')
    answer.json.return_value = {"id": "1", "client_secret": "s", "url": "https://pay.example.com", "transaction": {"url": "https://pay.example.com"}}
    with mock.patch("requests.post", return_value=answer) as post:
        got = payment_gateways.create_online_payment_intent(gateway, 99.5, "EGP", "DO-1", "01012345678", "Mona")
    assert got["status"] == "created" and got["payment_url"].startswith("https://")
    sent = json.dumps(post.call_args.kwargs.get("json") or post.call_args.kwargs.get("data"))
    assert "DO-1" in sent and ("9950" in sent or "99.5" in sent)
    monkeypatch.delenv(payment_gateways.GATEWAY_KEYS[gateway])
    assert payment_gateways.create_online_payment_intent(gateway, 1, "EGP", "DO-1")["status"] == "sandbox_intent"


# Alerts and marketing
def test_owner_alert_texts_and_audiences():
    assert alerts.discount_pct(100, 70) == 30 and alerts.discount_pct(0, 0) == 0
    text = alerts.daily_summary_text(3, 110, 100, 40, 1, "EGP")
    assert "+10%" in text and "1 tax" in text
    assert alerts.in_audience("New", 5, 1, 10, 100) and not alerts.in_audience("New", 5, 2, 10, 100)
    assert alerts.in_audience("At risk", 90, 3, 10, 100) and alerts.in_audience("Lost", 200, 3, 10, 100)
    assert alerts.in_audience("High spenders", 1, 9, 100, 100) and not alerts.in_audience("High spenders", 1, 9, 0, 0)


def test_campaign_reaches_only_people_who_agreed(frappe):
    doc = mock.MagicMock(company="C", audience="All", channel="SMS", message="Hi", status="Approved")
    frappe.get_doc.return_value = doc
    frappe.db.sql.return_value = [{"customer": c, "last_day": "2026-12-01", "visits": 2, "spend": 5} for c in ("yes", "no", "gone")]
    people = {"yes": {"mobile_no": "1", "consent_marketing": 1}, "no": {"mobile_no": "2", "consent_marketing": 0}, "gone": {"mobile_no": "3", "consent_marketing": 1, "is_anonymized": 1}}
    frappe.db.get_value.side_effect = lambda dt, name, *a, **k: people.get(name, "Egypt")
    with mock.patch("nexus_pharmacy.api.messaging.send_text", return_value={"status": "sent"}) as send:
        assert alerts.send_campaign("M") == {"sent": 1, "skipped": 2, "failed": 0}
    assert send.call_args.args[1] == "1" and "STOP" in send.call_args.args[2]


# Audit log and invoices to businesses
def test_changes_are_logged_without_secrets():
    old, new = audit.changed_fields({"price": 5, "modified": 1, "pos_pin_hash": "aa", "items": [1], "x": None}, {"price": 6, "modified": 2, "pos_pin_hash": "bb", "items": [2], "x": ""})
    assert old == {"price": "5", "pos_pin_hash": "(hidden)"} and new == {"price": "6", "pos_pin_hash": "(changed)"}


def test_business_invoice_lines():
    lines = sales_invoice.egypt_lines([{"code": "EG-1", "item_name": "A", "qty": 4, "base_net_amount": 100}], [{"base_tax_amount": 14}])
    assert lines == [{"item_code": "EG-1", "description": "A", "qty": 4.0, "unit_price": 25.0, "vat_rate": 0.14}]


def test_dashboard_for_a_branch_and_period(frappe, db):
    frappe.db.sql.side_effect = lambda q, p=None, as_dict=False: db.sql(q, p, as_dict)
    frappe.db.count.return_value = 2
    frappe.db.get_value.return_value = "C"
    d = dashboard.get_home_dashboard("C", None, from_date="2026-12-01", to_date="2026-12-30")
    assert d["sales"]["invoice_count"] == 3 and d["sales"]["revenue_today"] == 120
    assert d["top_items"][0]["item_code"] == "PAN" and d["rx_otc_split"] == [{"segment": "Cosmetic", "revenue": 120}]
    assert d["insurance_summary"]["receivable_amount"] == 80 and d["supplier_dues_this_week"] == 70


def test_a_branch_sees_only_the_transfer_requests_it_is_part_of(frappe):
    rows = [{"name": "MR1", "from_place": "A", "to_place": "B"}, {"name": "MR2", "from_place": "C", "to_place": "D"}]
    frappe.db.sql.return_value = rows
    with mock.patch.object(security, "permitted_values", return_value=["B"]), mock.patch.object(office, "assert_company_access"):
        assert [r["name"] for r in office.list_transfer_requests("C")] == ["MR1"]
    with mock.patch.object(security, "permitted_values", return_value=[]):
        assert len(office.list_transfer_requests("C")) == 2


def test_the_transfer_request_query_runs(db):
    assert db.sql(office.TRANSFER_REQUESTS, {"company": "C"}) == []


def test_a_supplier_e_invoice_is_read(frappe):
    reply = mock.MagicMock(ok=True)
    reply.json.return_value = {"invoice_id": "R1", "supplier_name": "Phoenix", "issue_date": "2026-12-01", "payable_amount": "119.00", "currency": "EUR"}
    with mock.patch.object(office.requests, "post", return_value=reply) as post, mock.patch.object(security, "validate_service_url", side_effect=lambda u: u):
        got = office.read_supplier_invoice("C", "PEludm9pY2UvPg==", "r1.xml")
    assert (got["invoice_id"], got["total"]) == ("R1", 119.0)
    assert post.call_args[0][0].endswith("/xrechnung/parse") and post.call_args[1]["json"]["xml"] == "<Invoice/>"
    with pytest.raises(Refused):
        office.read_supplier_invoice("C", "not base64!", "r1.xml")


def test_a_plan_refuses_only_what_goes_over_it(frappe):
    from nexus_pharmacy.doc_events import plan

    assert plan.over_limit("Basic", 0, 0) is None and plan.over_limit("Basic", 0, 1) == 1
    assert plan.over_limit("Pro", 1, 3) is None and plan.over_limit("Pro", 1, 4) == 4
    assert plan.over_limit("Enterprise", 1, 99) is None and plan.over_limit(None, 0, 99) is None

    class Doc(dict):
        __getattr__ = dict.get
        get_doc_before_save = lambda self: self.get("before")

    frappe.db.get_value.return_value = "Basic"
    frappe.get_all.return_value = ["Shop", "Shop"]
    till = {"company": "C", "warehouse": "Shop", "name": "T3"}
    with pytest.raises(Refused):
        plan.check_till(Doc(till))
    plan.check_till(Doc(till, before={"warehouse": "Shop", "disabled": 0}))  # an existing till can still be edited
    frappe.get_all.return_value = ["Shop"]
    plan.check_till(Doc(till))
    with pytest.raises(Refused):  # a second shop
        plan.check_till(Doc(till, warehouse="Other"))
    frappe.get_all.return_value = ["a", "b", "c", "c"]
    with pytest.raises(Refused):
        plan.check_person(Doc(allow="Company", for_value="C", user="d"))
    plan.check_person(Doc(allow="Company", for_value="C", user="a"))
