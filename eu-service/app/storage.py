"""SQLite persistence for EU FMD packs, KassenSichV TSE counters & 8-year XRechnung archive (WAL + thread-safe)."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Iterator


class ArchiveConflict(ValueError):
    """A different document is already archived under this number."""


ARCHIVE_TABLE = """
    CREATE TABLE IF NOT EXISTS {name} (
        tenant_id TEXT NOT NULL,
        invoice_id TEXT NOT NULL,
        direction TEXT NOT NULL,
        party TEXT NOT NULL DEFAULT '',
        retention_years INTEGER NOT NULL DEFAULT 8,
        xml_content TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (tenant_id, invoice_id, direction, party)
    )
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EuStorage:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or os.getenv("EU_DB_PATH", "eu_service.db")
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        """write=True takes the database's write lock at once, so another process can't read the same "last number"."""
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
            for statement in (
                """
                CREATE TABLE IF NOT EXISTS fmd_packs (
                    pack_key TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    gtin TEXT NOT NULL,
                    serial_no TEXT NOT NULL,
                    batch_no TEXT NOT NULL,
                    expiry_date TEXT NOT NULL,
                    status TEXT NOT NULL,
                    authority_notified INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS tse_transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    tse_serial_number TEXT NOT NULL,
                    transaction_number INTEGER NOT NULL,
                    signature_counter INTEGER NOT NULL,
                    signature_value TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            ):
                conn.execute(statement)
            self._add_columns(conn, "fmd_packs", {"tenant_id": "TEXT NOT NULL DEFAULT 'default'", "transaction_ref": "TEXT NOT NULL DEFAULT ''"})
            self._add_columns(
                conn,
                "tse_transactions",
                {"tenant_id": "TEXT NOT NULL DEFAULT 'default'", "transaction_ref": "TEXT", "record_json": "TEXT NOT NULL DEFAULT ''"},
            )
            self._migrate_archive(conn)
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_tse_ref ON tse_transactions (tenant_id, transaction_ref) WHERE transaction_ref IS NOT NULL"
            )
            for column in ("transaction_number", "signature_counter"):
                try:
                    conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS ux_tse_{column} ON tse_transactions (tenant_id, tse_serial_number, {column})")
                except sqlite3.IntegrityError as exc:
                    # Fiscal records can't be "cleaned up" by a program: a person has to look at them.
                    raise RuntimeError(f"tse_transactions has the same {column} twice. Have the records checked before starting.") from exc

    @staticmethod
    def _add_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
        known = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in known:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    @staticmethod
    def _migrate_archive(conn: sqlite3.Connection) -> None:
        """The first version kept one document per number for everyone together, and replaced it. Keep what is there."""
        cols = {r[1] for r in conn.execute("PRAGMA table_info(xrechnung_archive)")}
        conn.execute(ARCHIVE_TABLE.format(name="xrechnung_archive" if not cols or "party" in cols else "xrechnung_archive_new"))
        if cols and "party" not in cols:
            tenant = "tenant_id" if "tenant_id" in cols else "'default'"
            conn.execute(
                f"""INSERT INTO xrechnung_archive_new (tenant_id, invoice_id, direction, retention_years, xml_content, created_at)
                SELECT {tenant}, invoice_id, direction, retention_years, xml_content, created_at FROM xrechnung_archive"""
            )
            conn.execute("DROP TABLE xrechnung_archive")
            conn.execute("ALTER TABLE xrechnung_archive_new RENAME TO xrechnung_archive")
        for action in ("UPDATE", "DELETE"):  # archived invoices stay as they are (GoBD)
            conn.execute(
                f"""CREATE TRIGGER IF NOT EXISTS archive_no_{action.lower()} BEFORE {action} ON xrechnung_archive
                BEGIN SELECT RAISE(ABORT, 'archived invoices cannot be changed'); END"""
            )

    def record_pack(
        self, gtin: str, serial_no: str, tenant_id: str, transaction_ref: str, decide: Callable[[str | None], dict[str, Any]]
    ) -> dict[str, Any]:
        """Look the pack up, decide, and save as one step. The same sale sent again gets its first answer, not an alarm."""
        key = f"{tenant_id}:{gtin}:{serial_no}"
        with self._lock, self._connect(write=True) as conn:
            row = conn.execute("SELECT status, transaction_ref FROM fmd_packs WHERE pack_key = ?", (key,)).fetchone()
            status = str(row["status"]) if row else None
            repeated = bool(row and transaction_ref and row["transaction_ref"] == transaction_ref and status != "falsification_stop_art30")
            result = decide(None if repeated else status)
            if repeated:
                return {**result, "status": status}
            if not result["record"]:
                return result
            conn.execute(
                """
                INSERT INTO fmd_packs (pack_key, tenant_id, gtin, serial_no, batch_no, expiry_date, status, authority_notified, updated_at, transaction_ref)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pack_key) DO UPDATE SET
                    status=excluded.status,
                    authority_notified=excluded.authority_notified,
                    updated_at=excluded.updated_at
                """,
                (
                    key, tenant_id, gtin, serial_no, result["batch_no"], result["expiry_date"], result["status"],
                    1 if result["notify_authority"] else 0, _now(), transaction_ref,
                ),
            )
            return result

    def flush_art29_offline_buffer(self, tenant_id: str) -> int:
        with self._lock, self._connect(write=True) as conn:
            return conn.execute(
                "UPDATE fmd_packs SET status = 'decommissioned', updated_at = ? WHERE status = 'queued_offline_art29' AND tenant_id = ?",
                (_now(), tenant_id),
            ).rowcount

    def sign_next(
        self, tse_serial: str, tenant_id: str, transaction_ref: str | None, sign: Callable[[int, int], dict[str, Any]]
    ) -> dict[str, Any]:
        """Give out the next numbers and save the signature as one step. The same receipt sent again gets its first signature."""
        with self._lock, self._connect(write=True) as conn:
            if transaction_ref:
                known = conn.execute(
                    "SELECT record_json FROM tse_transactions WHERE tenant_id = ? AND transaction_ref = ?", (tenant_id, transaction_ref)
                ).fetchone()
                if known:
                    return json.loads(known["record_json"])
            row = conn.execute(
                "SELECT MAX(transaction_number) AS tx, MAX(signature_counter) AS sig FROM tse_transactions WHERE tse_serial_number = ? AND tenant_id = ?",
                (tse_serial, tenant_id),
            ).fetchone()
            record = sign(int(row["tx"] or 0) + 1, int(row["sig"] or 0) + 1)
            conn.execute(
                """
                INSERT INTO tse_transactions
                    (tenant_id, tse_serial_number, transaction_number, signature_counter, signature_value, created_at, transaction_ref, record_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant_id, tse_serial, record["transaction_number"], record["signature_counter"], record["signature_value"],
                    _now(), transaction_ref or None, json.dumps(record),
                ),
            )
            return record

    def archive_xrechnung(self, invoice_id: str, xml_content: str, direction: str, tenant_id: str, party: str = "") -> None:
        """Add only. The same document again changes nothing; another one under the same number is refused.

        `party` is the supplier of a received invoice: two suppliers can use the same number.
        """
        with self._lock, self._connect(write=True) as conn:
            known = conn.execute(
                "SELECT xml_content FROM xrechnung_archive WHERE tenant_id = ? AND invoice_id = ? AND direction = ? AND party = ?",
                (tenant_id, invoice_id, direction, party),
            ).fetchone()
            if known:
                if known["xml_content"] != xml_content:
                    raise ArchiveConflict(f"Invoice {invoice_id} is already archived with different content.")
                return
            conn.execute(
                """INSERT INTO xrechnung_archive (tenant_id, invoice_id, direction, party, retention_years, xml_content, created_at)
                VALUES (?, ?, ?, ?, 8, ?, ?)""",
                (tenant_id, invoice_id, direction, party, xml_content, _now()),
            )

    def summary(self, tenant_id: str) -> dict[str, int]:
        with self._lock, self._connect() as conn:

            def count(table: str, status: str | None = None) -> int:
                extra, args = (" AND status = ?", (tenant_id, status)) if status else ("", (tenant_id,))
                return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?{extra}", args).fetchone()[0]

            return {
                "fmd_decommissioned": count("fmd_packs", "decommissioned"),
                "fmd_offline_buffer_art29": count("fmd_packs", "queued_offline_art29"),
                "fmd_falsification_stops_art30": count("fmd_packs", "falsification_stop_art30"),
                "tse_signed_transactions": count("tse_transactions"),
                "xrechnung_archived_8y": count("xrechnung_archive"),
            }
