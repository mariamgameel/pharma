"""Service-to-service authentication and safe reading of XML from outside."""

from __future__ import annotations

import hmac
import os
import xml.etree.ElementTree as ET

from fastapi import Header, HTTPException

MAX_XML_CHARS = 5_000_000


def verify_service_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    """Fail closed: without a configured key nobody gets in, except in local development when that is asked for."""
    required = os.getenv("NEXUS_SERVICE_API_KEY", "").strip()
    if not required:
        if os.getenv("NEXUS_ALLOW_UNAUTHENTICATED_DEV") == "1":
            return
        raise HTTPException(status_code=503, detail="NEXUS_SERVICE_API_KEY is not configured; service is failing closed.")
    if not hmac.compare_digest((x_api_key or "").encode(), required.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing X-API-Key.")


def parse_xml(text: str) -> ET.Element:
    """Parse XML that has no document type or entities, which can be made to expand without end. Raises ValueError."""
    if len(text) > MAX_XML_CHARS:
        raise ValueError("The XML document is too large.")
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("XML with a DOCTYPE or entities is not accepted.")
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML document: {exc}") from exc
