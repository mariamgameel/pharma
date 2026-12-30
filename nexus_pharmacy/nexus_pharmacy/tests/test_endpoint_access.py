"""Every endpoint the back office opens to calls: who may call it, and how."""

from __future__ import annotations

import ast
import importlib
import inspect
import re
import sys
from pathlib import Path
from unittest import mock

import pytest

API = Path(__file__).parents[1] / "api"
# Open to people who are not signed in. Each one checks a code, a token or a signature itself.
GUEST = {
    "messaging.handle_whatsapp_webhook", "payment_gateways.payment_webhook", "storefront.get_storefront_catalog",
    "storefront.submit_storefront_order", "storefront.request_portal_otp", "storefront.verify_portal_otp",
    "storefront.get_customer_portal_summary", "storefront.update_customer_portal_consents", "storefront.request_customer_self_export",
    "integrations.public_items", "integrations.public_stock", "integrations.public_orders", "integrations.public_sales",
}
NO_DATA = {"privacy.build_dpia_template"}  # an empty form


def endpoints():
    for path in sorted(API.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        ast.parse(source)
        assert "@frappe.whitelist" not in source
        for options, name in re.findall(r"= frappe\.whitelist\((.*?)\)\((\w+)\)", source):
            yield f"{path.stem}.{name}", options


ALL = dict(endpoints())


class Denied(Exception):
    pass


def deny(*args, **kwargs):
    raise Denied(args[0] if args else "")


def test_only_the_known_endpoints_are_open_to_guests():
    assert {name for name, options in ALL.items() if "allow_guest" in options} == GUEST


@pytest.mark.parametrize("name", ALL)
def test_nothing_can_be_called_by_a_link(name):
    # The WhatsApp webhook also answers Meta's GET check, which changes nothing.
    assert ALL[name].endswith('methods=["GET", "POST"]' if name == "messaging.handle_whatsapp_webhook" else 'methods=["POST"]')


@pytest.mark.parametrize("name", sorted(set(ALL) - GUEST - NO_DATA))
def test_someone_without_a_role_is_refused(name):
    frappe = mock.MagicMock()
    del frappe.whitelist  # or loading a module here would replace its functions with mocks
    frappe.session.user = "stranger@example.com"
    frappe.get_roles.return_value = ["All", "Guest"]
    frappe.only_for.side_effect = frappe.throw.side_effect = deny
    frappe.get_request_header.return_value = None
    frappe.PermissionError = Denied
    frappe.db.get_value.return_value = "Company A"
    frappe.db.exists.return_value = None
    frappe.get_all.return_value = []
    frappe.cache.return_value.get_value.return_value = None
    modules = {m: mock.MagicMock() for m in ("frappe.utils", "frappe.utils.pdf", "frappe.utils.password", "erpnext", "erpnext.accounts", "erpnext.accounts.doctype",
               "erpnext.accounts.doctype.pos_invoice", "erpnext.accounts.doctype.pos_invoice.pos_invoice", "erpnext.accounts.doctype.pos_closing_entry",
               "erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry")}
    module, function = name.split(".")
    with mock.patch.dict(sys.modules, {"frappe": frappe, **modules}):
        call = getattr(importlib.import_module(f"nexus_pharmacy.api.{module}"), function)
        arguments = {p.name: "{}" if p.name.endswith("json") else "x" for p in inspect.signature(call).parameters.values() if p.default is p.empty}
        with pytest.raises(Denied):
            call(**arguments)
    for change in (frappe.db.set_value, frappe.db.delete, frappe.get_doc.return_value.insert, frappe.get_doc.return_value.submit):
        change.assert_not_called()
