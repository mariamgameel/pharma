"""Service-to-service authentication, and encryption of stored patient data."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException


def verify_service_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    """Fail closed: without a configured key nobody gets in, except in local development when that is asked for."""
    required = os.getenv("NEXUS_SERVICE_API_KEY", "").strip()
    if not required:
        if os.getenv("NEXUS_ALLOW_UNAUTHENTICATED_DEV") == "1":
            return
        raise HTTPException(status_code=503, detail="NEXUS_SERVICE_API_KEY is not configured; service is failing closed.")
    if not hmac.compare_digest((x_api_key or "").encode(), required.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing X-API-Key.")


def _cipher() -> Fernet | None:
    secret = os.getenv("SAUDI_PHI_ENCRYPTION_KEY", "").strip()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())) if secret else None


def seal(payload: dict[str, Any]) -> str:
    """Encrypted text for the database. Without a key nothing is kept: patient data is never written readable."""
    cipher = _cipher()
    return "enc:" + cipher.encrypt(json.dumps(payload).encode()).decode() if cipher else "not_stored"


def unseal(stored: str) -> dict[str, Any] | None:
    cipher = _cipher()
    if not cipher or not stored.startswith("enc:"):
        return None
    try:
        return json.loads(cipher.decrypt(stored[4:].encode()))
    except InvalidToken:
        return None
