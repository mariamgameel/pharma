"""Egypt ETA sign-in, receipt submission and result lookup (sandbox / preprod / live)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from typing import Any

ETA_ENDPOINTS = {
    "preprod": {"identity": "https://id.preprod.eta.gov.eg", "api": "https://api.preprod.invoicing.eta.gov.eg"},
    "live": {"identity": "https://id.eta.gov.eg", "api": "https://api.invoicing.eta.gov.eg"},
}


class ReceiptRejected(Exception):
    """The authority read the receipt and refused it. Sending the same thing again will not help."""


class EtaUnavailable(Exception):
    """No answer about this receipt: network, sign-in, or too many requests. Try again later."""


def flatten_errors(error: Any) -> str:
    """The authority nests the useful messages; collect them into one line."""
    found: list[str] = []

    def walk(node: Any):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            text = node.get("message") or (node.get("error") if isinstance(node.get("error"), str) else None)
            if text:
                where = node.get("propertyPath") or node.get("target")
                line = f"{text} ({where})" if where else str(text)
                if line not in found:
                    found.append(line)
            for key in ("error", "errors", "details", "innerError"):
                if isinstance(node.get(key), (dict, list)):
                    walk(node[key])

    walk(error)
    return "; ".join(found)[:1500] or json.dumps(error, ensure_ascii=False)[:1500]


class EtaHttpClient:
    """Signs in per till device and submits receipts."""

    def __init__(self, mode: str | None = None):
        self._explicit_mode = mode.lower() if mode else None
        self._lock = threading.Lock()
        self._tokens: dict[tuple, tuple[str, float]] = {}

    @property
    def mode(self) -> str:
        return self._explicit_mode or os.getenv("ETA_MODE", "sandbox").lower()

    def _token(self, device: dict[str, Any], fresh: bool = False, tenant_id: str = "default") -> str:
        import httpx

        client_id = device.get("client_id") or os.getenv("ETA_CLIENT_ID", "")
        client_secret = device.get("client_secret") or os.getenv("ETA_CLIENT_SECRET", "")
        preshared_key = str(device.get("preshared_key") or "")
        if not client_id or not client_secret:
            raise EtaUnavailable("This till has no ETA Client ID and Client Secret (POS Device Registry).")
        secret_hash = hashlib.sha256(client_secret.encode("utf-8")).hexdigest()
        psk_hash = hashlib.sha256(preshared_key.encode("utf-8")).hexdigest() if preshared_key else ""
        key = (tenant_id, self.mode, device["serial"], client_id, secret_hash, psk_hash)
        with self._lock:
            cached = self._tokens.get(key)
            if cached and not fresh and time.time() < cached[1] - 60:
                return cached[0]
        headers = {"posserial": device["serial"], "pososversion": device.get("os_version") or "Windows 11", "posmodelframework": "1"}
        if preshared_key:
            headers["presharedkey"] = preshared_key
        try:
            resp = httpx.post(
                f"{ETA_ENDPOINTS[self.mode]['identity']}/connect/token",
                data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret},
                headers=headers,
                timeout=20.0,
            )
        except httpx.HTTPError as exc:
            raise EtaUnavailable(f"The ETA sign-in service did not answer ({type(exc).__name__}).") from exc
        if resp.status_code != 200:
            raise EtaUnavailable(f"ETA refused this till's sign-in: {self._error_text(resp)}")
        body = resp.json()
        with self._lock:
            self._tokens[key] = (str(body["access_token"]), time.time() + float(body.get("expires_in", 3600)))
        return str(body["access_token"])

    @staticmethod
    def _error_text(resp) -> str:
        try:
            return flatten_errors(resp.json())
        except ValueError:
            return f"HTTP {resp.status_code}"

    def _call(self, method: str, path: str, device: dict[str, Any], tenant_id: str = "default", **kwargs):
        import httpx

        for fresh in (False, True):
            token = self._token(device, fresh, tenant_id=tenant_id)
            try:
                resp = httpx.request(
                    method,
                    f"{ETA_ENDPOINTS[self.mode]['api']}{path}",
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    timeout=20.0,
                    **kwargs,
                )
            except httpx.HTTPError as exc:
                raise EtaUnavailable(f"The ETA service did not answer ({type(exc).__name__}).") from exc
            if resp.status_code != 401:
                break
        return resp

    def submit(
        self,
        document: dict[str, Any],
        device: dict[str, Any],
        sent_before: bool = False,
        tenant_id: str = "default",
    ) -> dict[str, Any]:
        """Hand over one receipt. "accepted" means taken in; the authority finishes checking it afterwards."""
        uuid = document["header"]["uuid"]
        if self.mode == "sandbox":
            return {"status": "accepted_sandbox", "submission_uuid": f"SUB-{uuid[:16]}"}
        if sent_before:
            # The answer to an earlier try may have been lost. Never report one sale twice.
            found = self._call("GET", f"/api/v1/receipts/{uuid}/raw", device, tenant_id=tenant_id)
            if found.status_code == 200:
                return {"status": "accepted", "submission_uuid": found.json().get("submissionUUID") or ""}
        # ASCII-only JSON would arrive as the same text, but send Arabic as it was hashed.
        body = json.dumps({"receipts": [document], "signatures": []}, ensure_ascii=False).encode("utf-8")
        resp = self._call("POST", "/api/v1/receiptsubmissions", device, tenant_id=tenant_id, content=body)
        if resp.status_code in (400, 403) or (resp.status_code == 422 and "Retry-After" not in resp.headers):
            raise ReceiptRejected(self._error_text(resp))
        if resp.status_code not in (200, 202):
            raise EtaUnavailable(f"ETA could not take the receipt now: {self._error_text(resp)}")
        answer = resp.json()
        if answer.get("rejectedDocuments"):
            raise ReceiptRejected(flatten_errors(answer["rejectedDocuments"]))
        return {"status": "accepted", "submission_uuid": answer.get("submissionUUID") or answer.get("submissionId") or ""}

    def check(self, uuid: str, submission_uuid: str, device: dict[str, Any], tenant_id: str = "default") -> tuple[str, str]:
        """The authority's final word on a receipt it took in: ("valid" | "invalid" | "checking", errors)."""
        if self.mode == "sandbox":
            return "valid", ""
        resp = self._call(
            "GET",
            f"/api/v1/receiptsubmissions/{submission_uuid}/details",
            device,
            tenant_id=tenant_id,
            params={"PageNo": 1, "PageSize": 10},
        )
        if resp.status_code != 200:
            raise EtaUnavailable(f"ETA did not return the result: {self._error_text(resp)}")
        body = resp.json()
        receipt = next((r for r in body.get("receipts") or [] if r.get("uuid") == uuid), {})
        status = str(receipt.get("status") or body.get("status") or "").lower()
        if status == "valid":
            return "valid", ""
        if status in ("invalid", "cancelled"):
            errors = receipt.get("errors") or body.get("submissionErrors")
            return "invalid", flatten_errors(errors) if errors else f"Marked {status} by ETA"
        return "checking", ""
