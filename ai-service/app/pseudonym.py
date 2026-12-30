"""Pseudonymization utilities for AI analytics (DP-09, AI-GRD-03)."""

from __future__ import annotations

import hashlib
import hmac


def pseudonymize_customer_id(tenant_id: str, customer_id: str, tenant_salt: str) -> str:
    """Create a deterministic per-tenant pseudonymized customer token without storing PII (DP-09)."""
    msg = f"{tenant_id}:{customer_id}".encode("utf-8")
    digest = hmac.new(tenant_salt.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"CUST-{digest[:16].upper()}"
