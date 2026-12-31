"""Connecting a computer as a till, what a connected till may reach, and who may approve what on it."""

import json
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import pytest

from nexus_pharmacy.api import devices, pos, security

NOW = datetime(2027, 1, 1, 12, 0)
TILL = {"name": "TILL-1", "company": "A", "pos_profile": "P1", "active": 1}


class Refused(Exception):
    pass


@contextmanager
def site(row=None, *, roles=("Pharmacy Till Sync",), path="/api/method/x", key=None):
    def throw(message="", exc=None, *a, **k):
        raise Refused(message)

    frappe = mock.MagicMock()
    frappe.throw.side_effect = throw
    frappe.PermissionError = Refused
    frappe.get_roles.return_value = list(roles)
    frappe.session.user = "till-sync@pharmacy.eg"
    frappe.local = SimpleNamespace(request=SimpleNamespace(path=path, headers={}), request_ip="10.0.0.1")
    frappe.get_request_header.side_effect = lambda name, *a: key if name == devices.DEVICE_HEADER else None
    frappe.db.get_value.return_value = row
    utils = mock.MagicMock(now_datetime=lambda: NOW, get_datetime=lambda v: v)
    with mock.patch.dict(sys.modules, {"frappe": frappe, "frappe.utils": utils}), mock.patch.object(devices, "log_audit_event"):
        yield frappe


def test_only_a_connected_till_gets_through():
    with site(None) as frappe:
        with pytest.raises(Refused, match="not connected"):
            devices.check_till_device()
        frappe.db.get_value.assert_not_called()  # no key at all: nothing to look up
    with site(None, key="wrong"), pytest.raises(Refused, match="not connected"):
        devices.check_till_device()
    with site(TILL, key="right") as frappe:
        devices.check_till_device()
        assert frappe.db.get_value.call_args.args[1] == {"key_hash": devices._digest("right"), "active": 1}
        assert security.till_device()["name"] == "TILL-1"


def test_connecting_and_people_in_the_back_office_need_no_till_key():
    with site(None, path=devices.PAIR_PATH):
        devices.check_till_device()
    with site(None, roles=("Pharmacist",)):
        devices.check_till_device()
        assert security.till_device() is None


def test_a_code_works_once_and_only_in_time():
    row = {**TILL, "pairing_expires": NOW + timedelta(minutes=1)}
    with site(row) as frappe, mock.patch.object(devices, "too_many", return_value=False):
        got = devices.pair_till("abcd-2345")
        assert frappe.db.get_value.call_args.args[1]["pairing_hash"] == devices._digest("ABCD2345")
        saved = frappe.db.set_value.call_args.args[2]
        assert saved["key_hash"] == devices._digest(got["key"]) and saved["pairing_hash"] == ""
        assert (got["device"], got["company"], got["pos_profile"]) == ("TILL-1", "A", "P1")
        # A computer that still holds another branch's sales keeps them out of this one, and the code stays usable.
        frappe.db.set_value.reset_mock()
        with pytest.raises(Refused, match="still holds the data of P2"):
            devices.pair_till("ABCD2345", "P2")
        frappe.db.set_value.assert_not_called()
    for bad in (None, {**row, "pairing_expires": NOW - timedelta(seconds=1)}):
        with site(bad), mock.patch.object(devices, "too_many", return_value=False), pytest.raises(Refused, match="wrong or has expired"):
            devices.pair_till("ABCD2345")


def test_a_till_reaches_only_its_own_company_and_branch():
    with site({"company": "A", "warehouse": "W"}) as frappe:
        frappe.local.till_device = dict(TILL)
        with pytest.raises(Refused, match="belongs to A"):
            security.assert_company_access("B")
        with pytest.raises(Refused, match="sells for P1"):
            security.assert_pos_profile("P2", "A")


def details(*lines, kind="sale"):
    return json.dumps({"type": kind, "id": "x", "items": [["ITEM", "B", qty, 10, disc] for qty, disc in lines]})


def test_own_discounts_and_refunds_need_someone_else():
    with site(10):  # this person's own limit
        assert not security.needs_second_person(details((1, 10)), "sara")
        assert security.needs_second_person(details((1, 0), (1, 10.5)), "sara")
        assert security.needs_second_person(details((-1, 0)), "sara")
        assert not security.needs_second_person(details((1, 50), kind="delivery"), "sara")
        assert not security.needs_second_person("not json", "sara")
        assert not security.needs_second_person(None, "sara")


@pytest.mark.parametrize("roles,signed_in,answer", [
    (["Pharmacist"], "sara", {"ok": False, "reason": "second_person"}),
    (["Pharmacist"], "ahmed", {"ok": True, "proof": "signed"}),
    (["Pharmacy Owner"], "sara", {"ok": True, "proof": "signed"}),
])
def test_the_pin_check_refuses_self_approval(roles, signed_in, answer):
    with site(5, roles=roles), mock.patch.multiple(
        security, acting_user=lambda: signed_in, _try_pin=mock.Mock(return_value=None), log_audit_event=mock.Mock(), issue_till_proof=lambda *a: "signed"
    ):
        with mock.patch.dict(sys.modules, {"frappe.utils.password": mock.MagicMock()}):
            assert security.check_till_pin("sara", "7305", "approve", details((1, 20))) == answer


def test_self_approval_made_offline_is_reported():
    with site(None, roles=("Pharmacist",)) as frappe:
        for requester, told in (("sara", True), ("ahmed", False)):
            state = {"user": "sara", "problem": None, "used": False, "requester": requester}
            frappe.flags.get.side_effect = lambda k, s=state: s if k == "till_approval" else None
            security.assert_valid_pin_approval("sara", "return")
            assert bool(state["problem"]) is told
            state["problem"] = None
            security.assert_valid_pin_approval("sara", "controlled_drug_sale")  # a pharmacist's own PIN is enough
            assert state["problem"] is None


def test_discount_limit_is_the_persons_own():
    for stored, limit in ((None, 5.0), (0, 0.0), (12.5, 12.5), ("7", 7.0)):
        with site(stored):
            assert security.discount_limit("ahmed") == limit


def test_receipts_waiting_for_details_do_not_hold_back_newer_ones():
    queue = [{"name": f"old{i}", "message_type": "ETA e-Receipt"} for i in range(60)] + [{"name": "new", "message_type": "ETA e-Receipt"}]
    with site() as frappe, mock.patch.object(pos, "send_compliance_message", return_value=True) as send:
        frappe.get_all.return_value = queue
        pos.dispatch_pending_compliance_messages()
        assert send.call_args.args == ("new",) and send.call_count == 61


def test_a_service_that_is_down_does_not_stop_the_others():
    queue = [{"name": f"e{i}", "message_type": "ETA e-Receipt"} for i in range(10)] + [{"name": "z", "message_type": "ZATCA Phase 2"}]
    with site() as frappe, mock.patch.object(pos, "send_compliance_message", side_effect=lambda n: n == "z") as send:
        frappe.get_all.return_value = queue
        pos.dispatch_pending_compliance_messages()
        assert [c.args[0] for c in send.call_args_list] == ["e0", "e1", "e2", "z"]
