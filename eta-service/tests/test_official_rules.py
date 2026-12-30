"""The receipt must follow the authority's published rules exactly, or every sale is refused."""

import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from app import main
from app.eta_client import EtaHttpClient, EtaUnavailable, ReceiptRejected
from app.eta_core import MissingDetails, build_eta_receipt_document, find_missing, generate_eta_receipt_uuid, is_gs1_code, serialize_eta_canonical


def sale(**over):
    base = {
        "tenant_id": "T", "receipt_number": "INV-1", "issued_at": datetime.now(timezone.utc).isoformat(), "total_amount": 1076.6,
        "payment_method": "C",
        "seller": {"rin": "123456789", "name": "صيدلية", "activity_code": "4772", "branch_code": "0", "governorate": "Cairo", "city": "Nasr City", "street": "Main", "building": "1"},
        "device": {"code": "POS-1", "serial": "SER-1", "client_id": "id", "client_secret": "secret"},
        "items": [
            {"item_code": "PAN", "tax_code": "EG-123456789-PAN", "description": 'Panadol "500"\n mg', "qty": 2, "gross": 62, "net": 62, "vat_rate": 0},
            {"item_code": "SPF", "tax_code": "3337875737562", "description": "SPF50", "qty": 1, "gross": 1000, "net": 890, "vat_rate": 14},
        ],
    }
    return {**base, **over}


class TestDocument(unittest.TestCase):
    def test_serialization_matches_the_official_example(self):
        # From one-doc.json and one-doc-serialized.json.txt on the ETA SDK site.
        doc = {"totalAmount": "5191.50", "bankAccountIBAN": "", "taxTotals": [{"taxType": "T1", "amount": "477.54"}, {"taxType": "T2", "amount": "365.47"}]}
        self.assertEqual(
            serialize_eta_canonical(doc),
            '"TOTALAMOUNT""5191.50""BANKACCOUNTIBAN""""TAXTOTALS""TAXTOTALS""TAXTYPE""T1""AMOUNT""477.54""TAXTOTALS""TAXTYPE""T2""AMOUNT""365.47"',
        )

    def test_uuid_can_be_recomputed_from_the_text_that_is_sent(self):
        doc = build_eta_receipt_document(sale()).document
        # What the authority does: read our text, keep numbers as written, blank the uuid, hash.
        received = json.loads(json.dumps(doc, ensure_ascii=False), parse_float=str, parse_int=str)
        uuid = received["header"]["uuid"]
        received["header"]["uuid"] = ""
        self.assertEqual(hashlib.sha256(serialize_eta_canonical(received).encode()).hexdigest(), uuid)
        self.assertEqual(generate_eta_receipt_uuid(doc), uuid)

    def test_figures_follow_the_official_calculations(self):
        doc = build_eta_receipt_document(sale()).document
        for x in doc["itemData"]:
            discount = sum(d["amount"] for d in x.get("commercialDiscountData", []))
            self.assertAlmostEqual(x["totalSale"], x["quantity"] * x["unitPrice"], 4)
            self.assertAlmostEqual(x["netSale"], x["totalSale"] - discount, 4)
            self.assertAlmostEqual(x["total"], x["netSale"] + x["taxableItems"][0]["amount"], 4)
        self.assertEqual([x["taxableItems"][0]["subType"] for x in doc["itemData"]], ["V003", "V009"])
        self.assertEqual((doc["totalSales"], doc["totalCommercialDiscount"], doc["netAmount"], doc["totalAmount"]), (1062, 110, 952, 1076.6))
        self.assertEqual(doc["taxTotals"], [{"taxType": "T1", "amount": 124.6}])
        self.assertEqual(doc["itemData"][0]["description"], "Panadol '500' mg")

    def test_qr_carries_total_and_seller(self):
        self.assertTrue(build_eta_receipt_document(sale()).qr_url.endswith("Z#Total:1076.60,IssuerRIN:123456789"))

    def test_buyer_is_named_only_when_the_law_asks(self):
        named = {"buyer_name": "Mona", "buyer_national_id": "2" * 14}
        self.assertEqual(build_eta_receipt_document(sale(**named)).document["buyer"], {"type": "P"})
        # Judged by the lines, so a small total_amount from the till can't hide a large sale.
        large = [{"item_code": "PAN", "tax_code": "EG-123456789-PAN", "description": "P", "qty": 1, "gross": 150000, "net": 150000, "vat_rate": 0}]
        self.assertEqual(build_eta_receipt_document(sale(total_amount=1, items=large, **named)).document["buyer"]["name"], "Mona")
        self.assertIn("Customer", find_missing(sale(total_amount=1, items=large))[0])

    def test_insurer_share(self):
        doc = build_eta_receipt_document(sale(insurer="MetLife", insurer_share=861.28)).document
        self.assertEqual((doc["contractor"]["amount"], doc["beneficiary"]["amount"]), (861.28, 215.32))

    def test_returns(self):
        ret = sale(is_return=True, original_uuid="a" * 64, original_issued_at="2026-01-01T10:00:00Z")
        known = build_eta_receipt_document(ret).document
        self.assertEqual((known["documentType"]["receiptType"], known["header"]["referenceUUID"]), ("r", "a" * 64))
        before = build_eta_receipt_document(ret, original_known=False).document
        self.assertEqual((before["documentType"]["receiptType"], before["header"]["documentUseReason"]), ("RWR", "B"))
        self.assertNotIn("referenceUUID", before["header"])

    def test_says_what_is_missing(self):
        with self.assertRaises(MissingDetails) as caught:
            build_eta_receipt_document(sale(seller={"rin": "12"}, device={}, items=[{"item_code": "X", "tax_code": "X"}]))
        text = str(caught.exception)
        for part in ("Tax ID", "Activity Code", "Tax Branch Code", "Building Number", "POS Serial", "Item X"):
            self.assertIn(part, text)

    def test_gs1_check_digit(self):
        self.assertTrue(is_gs1_code("3337875737562"))
        self.assertFalse(is_gs1_code("3337875737563"))


class ServiceCase(unittest.TestCase):
    def setUp(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.mode = "sandbox"
        for target in (
            mock.patch.object(main.storage, "db_path", path),
            mock.patch.object(EtaHttpClient, "mode", new_callable=mock.PropertyMock, side_effect=lambda: self.mode),
        ):
            target.start()
            self.addCleanup(target.stop)
        main.storage._init_schema()
        main.eta_client._tokens.clear()
        self.web = TestClient(main.app, headers={"X-API-Key": "test-service-key"})

    def submit(self, **over):
        return self.web.post("/api/v1/eta/receipts/submit", json=sale(**over))


class TestChain(ServiceCase):
    def test_each_receipt_follows_the_last_and_repeats_are_harmless(self):
        now = datetime.now(timezone.utc).isoformat()
        first = self.submit(issued_at=now).json()
        second = self.submit(receipt_number="INV-2").json()
        self.assertEqual((first["previous_uuid"], second["previous_uuid"]), ("", first["uuid"]))
        self.assertEqual(self.submit(issued_at=now).json()["uuid"], first["uuid"])

    def test_corrected_receipt_keeps_its_place_and_names_the_old_one(self):
        self.mode = "preprod"
        now = datetime.now(timezone.utc).isoformat()
        client = main.eta_client
        with mock.patch.object(client, "submit", side_effect=ReceiptRejected("bad code")):
            refused = self.submit(issued_at=now)
        self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (422, "rejected"))
        old = main.storage.latest("INV-1", "T", "preprod")["uuid"]
        with mock.patch.object(client, "submit", return_value={"status": "accepted", "submission_uuid": "S"}):
            other = self.submit(receipt_number="INV-2").json()
            fixed = self.submit(issued_at=now, payment_method="V").json()
            third = self.submit(receipt_number="INV-3").json()
        self.assertEqual(other["previous_uuid"], old)
        self.assertEqual((fixed["previous_uuid"], fixed["eta_document"]["header"]["referenceOldUUID"]), ("", old))
        self.assertEqual(third["previous_uuid"], other["uuid"])

    def test_test_receipts_stay_out_of_the_live_chain(self):
        self.submit()
        self.mode = "live"
        with mock.patch.object(main.eta_client, "submit", return_value={"status": "accepted", "submission_uuid": "S"}):
            self.assertEqual(self.submit(receipt_number="INV-2").json()["previous_uuid"], "")

    def test_too_late_and_missing(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        self.assertEqual(self.submit(issued_at=old).json()["detail"]["code"], "too_late")
        self.assertEqual(self.submit(seller={}).json()["detail"]["code"], "missing_details")
        self.assertIsNone(main.storage.latest("INV-1", "T", "sandbox"))


class TestAuthority(ServiceCase):
    """Against a stand-in for the ETA servers that recomputes the UUID the way they do."""

    def setUp(self):
        super().setUp()
        self.mode = "preprod"
        self.taken, self.logins, self.lose_answer, self.verdict = {}, [], False, {"status": "Valid"}

        def server(method, url, headers=None, content=None, data=None, **kw):
            answer = lambda code, body: httpx.Response(code, json=body, request=httpx.Request(method, url))
            if url.endswith("/connect/token"):
                self.logins.append((headers, data))
                return answer(200, {"access_token": "tok", "expires_in": 3600})
            if url.endswith("/raw"):
                uuid = url.split("/")[-2]
                return answer(200, {"submissionUUID": "SUB"}) if uuid in self.taken else answer(404, {})
            if url.endswith("/details"):
                return answer(200, {"status": "x", "receipts": [{"uuid": u, **self.verdict} for u in self.taken]})
            doc = json.loads(content, parse_float=str, parse_int=str)["receipts"][0]
            uuid, doc["header"]["uuid"] = doc["header"]["uuid"], ""
            if hashlib.sha256(serialize_eta_canonical(doc).encode()).hexdigest() != uuid or uuid in self.taken:
                return answer(202, {"rejectedDocuments": [{"error": {"message": "Validation Error", "details": [{"message": "bad uuid", "target": "uuid"}]}}]})
            self.taken[uuid] = doc
            if self.lose_answer:
                raise httpx.ReadTimeout("lost")
            return answer(202, {"submissionUUID": "SUB", "acceptedDocuments": [{"uuid": uuid}], "rejectedDocuments": []})

        for name, fake in (("request", server), ("post", lambda url, **kw: server("POST", url, **kw))):
            patch = mock.patch.object(httpx, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def check(self):
        ask = {"tenant_id": "T", "receipt_number": "INV-1", "device": sale()["device"]}
        return self.web.post("/api/v1/eta/receipts/check", json=ask).json()

    def test_accepted_then_validated(self):
        self.assertEqual(self.submit().json()["status"], "accepted")
        headers, data = self.logins[0]
        self.assertEqual((headers["posserial"], data["client_secret"]), ("SER-1", "secret"))
        self.assertEqual(self.check()["result"], "valid")

    def test_late_refusal_is_explained(self):
        self.submit()
        self.verdict = {"status": "Invalid", "errors": [{"stepName": "Codes", "error": {"propertyPath": "itemCode", "error": "Code not active"}}]}
        self.assertEqual(self.check(), {"result": "invalid", "errors": "Code not active (itemCode)"})

    def test_lost_answer_never_reports_the_sale_twice(self):
        now = datetime.now(timezone.utc).isoformat()
        self.lose_answer = True
        self.assertEqual(self.submit(issued_at=now).status_code, 502)
        self.lose_answer = False
        self.assertEqual(self.submit(issued_at=now).json()["status"], "accepted")
        self.assertEqual(len(self.taken), 1)

    def test_no_sign_in_details(self):
        with mock.patch.dict(os.environ, {"ETA_CLIENT_ID": "", "ETA_CLIENT_SECRET": ""}), self.assertRaises(EtaUnavailable):
            main.eta_client.submit({"header": {"uuid": "u"}}, {"serial": "S"})


if __name__ == "__main__":
    unittest.main()
