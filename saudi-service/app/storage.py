"""SQLite persistence for ZATCA Phase 2 ICV/PIH chain, SFDA RSD events, shortage notices & NPHIES claims (WAL + thread-safe)."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

from app.security import seal
from app.zatca import ZATCA_GENESIS_PIH


class InvoiceConflict(ValueError):
    """Something else was already reported under this number."""


class SaudiStorage:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or os.getenv("SAUDI_DB_PATH", "saudi_service.db")
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        """write=True takes the database's write lock at once, so another process can't read the same "last invoice"."""
        conn = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect(write=True) as conn:
            for statement in """
                CREATE TABLE IF NOT EXISTS zatca_invoices (
                    invoice_uuid TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    invoice_number TEXT NOT NULL,
                    branch_code TEXT NOT NULL,
                    icv INTEGER NOT NULL,
                    invoice_hash_b64 TEXT NOT NULL,
                    previous_invoice_hash TEXT NOT NULL,
                    qr_code_b64 TEXT NOT NULL,
                    ubl_xml TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rsd_events (
                    message_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    event_type TEXT NOT NULL,
                    pharmacy_gln TEXT NOT NULL,
                    pack_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS shortage_notices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    item_code TEXT NOT NULL,
                    sfda_code TEXT NOT NULL,
                    expected_interruption_date TEXT NOT NULL,
                    lead_days INTEGER NOT NULL,
                    compliant_180d INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nphies_claims (
                    claim_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    insurer_id TEXT NOT NULL,
                    approval_no TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """.split(";"):
                conn.execute(statement)
            tenant = {"tenant_id": "TEXT NOT NULL DEFAULT 'default'"}
            for table, columns in {
                "zatca_invoices": {**tenant, "ubl_xml": "TEXT NOT NULL DEFAULT ''", "request_hash": "TEXT NOT NULL DEFAULT ''"},
                "rsd_events": tenant,
                "shortage_notices": tenant,
                "nphies_claims": {**tenant, "claim_ref": "TEXT", "request_hash": "TEXT NOT NULL DEFAULT ''"},
            }.items():
                known = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in known:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_claim_ref ON nphies_claims (tenant_id, claim_ref) WHERE claim_ref IS NOT NULL")
            for name, columns in (("number", "tenant_id, invoice_number"), ("icv", "tenant_id, branch_code, icv")):
                try:
                    conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS ux_zatca_{name} ON zatca_invoices ({columns})")
                except sqlite3.IntegrityError as exc:
                    # Fiscal records can't be "cleaned up" by a program: a person has to look at them.
                    raise RuntimeError(f"zatca_invoices has the same {name} twice. Have the records checked before starting.") from exc

    def add_zatca_invoice(
        self, tenant_id: str, branch_code: str, invoice_number: str, request_hash: str, build: Callable[[int, str], dict[str, Any]]
    ) -> dict[str, Any]:
        """Take the next place in the chain, build and save as one step. The same invoice sent again gets its first answer."""
        with self._lock, self._connect(write=True) as conn:
            known = conn.execute(
                "SELECT * FROM zatca_invoices WHERE tenant_id = ? AND invoice_number = ?", (tenant_id, invoice_number)
            ).fetchone()
            if known:
                if known["request_hash"] != request_hash:
                    raise InvoiceConflict(f"Invoice {invoice_number} was already reported with different content.")
                return dict(known)
            last = conn.execute(
                "SELECT icv, invoice_hash_b64 FROM zatca_invoices WHERE branch_code = ? AND tenant_id = ? ORDER BY icv DESC LIMIT 1",
                (branch_code, tenant_id),
            ).fetchone()
            row = {
                **build(int(last["icv"]) + 1 if last else 1, str(last["invoice_hash_b64"]) if last else ZATCA_GENESIS_PIH),
                "tenant_id": tenant_id, "branch_code": branch_code, "invoice_number": invoice_number, "request_hash": request_hash,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            conn.execute(f"INSERT INTO zatca_invoices ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            return row

    def save_rsd_event(self, msg: dict[str, Any], status: str, tenant_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO rsd_events (message_id, tenant_id, event_type, pharmacy_gln, pack_count, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (msg["messageId"], tenant_id, msg["eventType"], msg["pharmacyGLN"], len(msg["productList"]), status, json.dumps(msg), now),
            )

    def save_shortage_notice(
        self, item_code: str, sfda_code: str, expected_date: str, lead_days: int, compliant: bool, reason: str, tenant_id: str
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO shortage_notices (tenant_id, item_code, sfda_code, expected_interruption_date, lead_days, compliant_180d, reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (tenant_id, item_code, sfda_code, expected_date, lead_days, 1 if compliant else 0, reason, now),
            )

    def shortage_notices(self, tenant_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """SELECT item_code, sfda_code, expected_interruption_date AS expected_date, lead_days, compliant_180d AS compliant, reason, created_at
                FROM shortage_notices WHERE tenant_id = ? ORDER BY id DESC LIMIT 100""",
                (tenant_id,),
            ).fetchall()
        return [{**dict(r), "compliant": bool(r["compliant"])} for r in rows]

    def add_nphies_claim(
        self, tenant_id: str, claim_ref: str | None, request_hash: str, insurer_id: str, status: str, payload: dict[str, Any]
    ) -> tuple[str, str]:
        """Save a claim, encrypted, and return its id and status. The same reference again gives the first one back."""
        with self._lock, self._connect(write=True) as conn:
            if claim_ref:
                known = conn.execute(
                    "SELECT claim_id, status, request_hash FROM nphies_claims WHERE tenant_id = ? AND claim_ref = ?", (tenant_id, claim_ref)
                ).fetchone()
                if known:
                    if known["request_hash"] != request_hash:
                        raise InvoiceConflict(f"Claim {claim_ref} was already sent with different content.")
                    return known["claim_id"], known["status"]
            conn.execute(
                """INSERT INTO nphies_claims (claim_id, tenant_id, insurer_id, approval_no, status, payload_json, created_at, claim_ref, request_hash)
                VALUES (?, ?, ?, '', ?, ?, ?, ?, ?)""",
                (payload["id"], tenant_id, insurer_id, status, seal(payload), datetime.now(timezone.utc).isoformat(), claim_ref or None, request_hash),
            )
            return payload["id"], status

    def claim_status(self, tenant_id: str, claim_id: str) -> str | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT status FROM nphies_claims WHERE tenant_id = ? AND claim_id = ?", (tenant_id, claim_id)).fetchone()
            return str(row["status"]) if row else None

    def get_reconciliation_summary(self, tenant_id: str) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            return {
                table: conn.execute(f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?", (tenant_id,)).fetchone()[0]
                for table in ("zatca_invoices", "rsd_events", "shortage_notices", "nphies_claims")
            }
