"""SQLite record of every receipt built for the Egyptian tax authority, and the per-till chain between them."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

ACCEPTED = ("accepted", "accepted_sandbox", "valid")


class ChainMoved(Exception):
    """Another process reported something for this till in the meantime. Try again."""


class EtaStorage:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or os.getenv("ETA_DB_PATH", "eta_service.db")
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self, write: bool = False) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE;")
            yield conn
            if write:
                conn.execute("COMMIT;")
        except Exception:
            if write and conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect(write=True) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS eta_receipts (
                    uuid TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    receipt_number TEXT NOT NULL,
                    pos_device TEXT NOT NULL,
                    previous_uuid TEXT NOT NULL,
                    qr_url TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 1,
                    error_message TEXT NOT NULL DEFAULT '',
                    eta_document_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(eta_receipts)").fetchall()}
            for name, default in (("tenant_id", "default"), ("mode", "sandbox"), ("submission_uuid", "")):
                if name not in cols:
                    conn.execute(f"ALTER TABLE eta_receipts ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS eta_b2b_invoices (
                    uuid TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    invoice_number TEXT NOT NULL,
                    document_type TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    eta_document_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(tenant_id, invoice_number)
                )
                """
            )

    def get_last_uuid(self, pos_device: str, tenant_id: str, mode: str) -> str:
        """UUID of the last receipt this till issued, whatever the authority made of it: refused ones stay in the chain.

        A corrected receipt takes the place of the one it replaces. Test receipts never enter the live chain.
        """
        with self._lock, self._connect() as conn:
            return self._last_uuid(conn, pos_device, tenant_id, mode)

    @staticmethod
    def _last_uuid(conn: sqlite3.Connection, pos_device: str, tenant_id: str, mode: str) -> str:
        row = conn.execute(
            """
            SELECT uuid FROM eta_receipts
            WHERE tenant_id = :t AND mode = :m AND receipt_number = (
                SELECT receipt_number FROM eta_receipts
                WHERE pos_device = :d AND tenant_id = :t AND mode = :m
                GROUP BY receipt_number ORDER BY MIN(rowid) DESC LIMIT 1
            )
            ORDER BY rowid DESC LIMIT 1
            """,
            {"d": pos_device, "t": tenant_id, "m": mode},
        ).fetchone()
        return str(row["uuid"]) if row else ""

    def latest(self, receipt_number: str, tenant_id: str, mode: str) -> dict[str, Any] | None:
        """The newest version of this receipt."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM eta_receipts WHERE receipt_number = ? AND tenant_id = ? AND mode = ? ORDER BY rowid DESC LIMIT 1",
                (receipt_number, tenant_id, mode),
            ).fetchone()
            return dict(row) if row else None

    def knows(self, uuid: str, tenant_id: str, mode: str) -> bool:
        with self._lock, self._connect() as conn:
            return bool(
                conn.execute(
                    "SELECT 1 FROM eta_receipts WHERE uuid = ? AND tenant_id = ? AND mode = ?",
                    (uuid, tenant_id, mode),
                ).fetchone()
            )

    def add(self, uuid: str, receipt_number: str, pos_device: str, previous_uuid: str, qr_url: str,
            document: dict[str, Any], tenant_id: str, mode: str, replaces: str = "") -> None:
        """Record a receipt before it is sent, so a lost answer can never lose the receipt.

        Checked again under the database's write lock: two receipts must never follow the same one.
        `replaces` is the version of this receipt that a corrected one takes over from.
        """
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect(write=True) as conn:
            newest = conn.execute(
                "SELECT uuid FROM eta_receipts WHERE receipt_number = ? AND tenant_id = ? AND mode = ? ORDER BY rowid DESC LIMIT 1",
                (receipt_number, tenant_id, mode),
            ).fetchone()
            if (newest["uuid"] if newest else "") != replaces:
                raise ChainMoved
            if not replaces and self._last_uuid(conn, pos_device, tenant_id, mode) != previous_uuid:
                raise ChainMoved
            conn.execute(
                """
                INSERT INTO eta_receipts (uuid, tenant_id, receipt_number, pos_device, previous_uuid, qr_url, status,
                    attempts, eta_document_json, created_at, updated_at, mode)
                VALUES (?, ?, ?, ?, ?, ?, 'retry', 0, ?, ?, ?, ?)
                """,
                (uuid, tenant_id, receipt_number, pos_device, previous_uuid, qr_url,
                 json.dumps(document, ensure_ascii=False), now, now, mode),
            )

    def set_status(
        self,
        uuid: str,
        status: str,
        error: str = "",
        submission_uuid: str | None = None,
        attempt: bool = False,
        tenant_id: str | None = None,
    ) -> None:
        with self._lock, self._connect(write=True) as conn:
            if tenant_id is not None:
                conn.execute(
                    """
                    UPDATE eta_receipts SET status = ?, error_message = ?, submission_uuid = COALESCE(?, submission_uuid),
                        attempts = attempts + ?, updated_at = ? WHERE uuid = ? AND tenant_id = ?
                    """,
                    (status, error[:1500], submission_uuid, int(attempt), datetime.now(timezone.utc).isoformat(), uuid, tenant_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE eta_receipts SET status = ?, error_message = ?, submission_uuid = COALESCE(?, submission_uuid),
                        attempts = attempts + ?, updated_at = ? WHERE uuid = ?
                    """,
                    (status, error[:1500], submission_uuid, int(attempt), datetime.now(timezone.utc).isoformat(), uuid),
                )

    def list_retry_receipts(self, tenant_id: str, mode: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM eta_receipts WHERE tenant_id = ? AND mode = ? AND status = 'retry' ORDER BY rowid ASC",
                (tenant_id, mode),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_b2b_invoice(
        self,
        uuid: str,
        tenant_id: str,
        invoice_number: str,
        document_type: str,
        mode: str,
        status: str,
        document: dict[str, Any],
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO eta_b2b_invoices (uuid, tenant_id, invoice_number, document_type, mode, status, eta_document_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (uuid, tenant_id, invoice_number, document_type, mode, status, json.dumps(document, ensure_ascii=False), now),
            )

    def get_health_summary(self, tenant_id: str) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT status, COUNT(*) FROM eta_receipts WHERE tenant_id = ? GROUP BY status", (tenant_id,)).fetchall()
        counts = {r[0]: r[1] for r in rows}
        accepted = sum(counts.get(s, 0) for s in ACCEPTED)
        return {"accepted_receipts": accepted, "failed_receipts": sum(counts.values()) - accepted}
