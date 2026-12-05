"""Durable SQLite persistence store for TraceNetX watchlists, dispositions, and audit logs.

Configured via STATE_DB_PATH (defaults to tracenetx_state.db alongside this module).
Provides a clean interface seam for Redis/PostgreSQL backing in production deployments.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "tracenetx_state.db")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class StateStore:
    """Thread-safe SQLite-backed store for investigator watchlists, dispositions, and audit trails."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or os.environ.get("STATE_DB_PATH") or DEFAULT_DB_PATH
        self._lock = threading.RLock()
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        """Initialize or migrate persistent SQLite tables."""
        with self._lock, closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS watchlist_indicators (
                    indicator TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    threat_score REAL NOT NULL,
                    indicator_type TEXT NOT NULL,
                    domain TEXT,
                    ip TEXT,
                    confirmed_fraud INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_dispositions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT NOT NULL,
                    account_id TEXT UNIQUE NOT NULL,
                    disposition TEXT NOT NULL,
                    actor TEXT NOT NULL DEFAULT 'investigator',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    target TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def upsert_watchlist(
        self,
        indicator: str,
        source: str,
        threat_score: float,
        indicator_type: str = "payee",
        domain: str | None = None,
        ip: str | None = None,
        confirmed_fraud: bool = False,
    ) -> dict[str, Any]:
        """Insert or update a watchlist indicator and append an audit record transactionally."""
        now = _utc_now()
        entry = {
            "indicator": indicator,
            "source": source,
            "threat_score": float(threat_score),
            "indicator_type": indicator_type,
            "domain": domain,
            "ip": ip,
            "confirmed_fraud": bool(confirmed_fraud),
            "updated_at": now,
        }
        keys = [indicator]
        if domain:
            keys.append(domain)
        if ip:
            keys.append(ip)

        with self._lock, closing(self._connect()) as conn, conn:
            for key in keys:
                conn.execute(
                    """
                    INSERT INTO watchlist_indicators
                        (indicator, source, threat_score, indicator_type, domain, ip, confirmed_fraud, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(indicator) DO UPDATE SET
                        source=excluded.source,
                        threat_score=excluded.threat_score,
                        indicator_type=excluded.indicator_type,
                        domain=excluded.domain,
                        ip=excluded.ip,
                        confirmed_fraud=excluded.confirmed_fraud,
                        updated_at=excluded.updated_at
                    """,
                    (key, source, float(threat_score), indicator_type, domain, ip, int(confirmed_fraud), now),
                )
            conn.execute(
                "INSERT INTO audit_log (event_type, target, detail, created_at) VALUES (?, ?, ?, ?)",
                ("WATCHLIST_UPSERT", indicator, f"source={source} score={threat_score}", now),
            )
        return entry

    def get_watchlist(self, indicator: str | None) -> dict[str, Any] | None:
        """Fetch an active watchlist entry by indicator, domain, or IP."""
        if not indicator:
            return None
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM watchlist_indicators WHERE indicator = ?",
                (str(indicator),),
            ).fetchone()
            if not row:
                return None
            return {
                "indicator": row["indicator"],
                "source": row["source"],
                "threat_score": float(row["threat_score"]),
                "indicator_type": row["indicator_type"],
                "domain": row["domain"],
                "ip": row["ip"],
                "confirmed_fraud": bool(row["confirmed_fraud"]),
                "updated_at": row["updated_at"],
            }

    def record_disposition(
        self,
        case_id: str,
        account_id: str,
        disposition: str,
        actor: str = "investigator",
    ) -> dict[str, Any]:
        """Persist analyst disposition and update watchlist/cleared state atomically."""
        now = _utc_now()
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO account_dispositions (case_id, account_id, disposition, actor, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    case_id=excluded.case_id,
                    disposition=excluded.disposition,
                    actor=excluded.actor,
                    created_at=excluded.created_at
                """,
                (case_id, account_id, disposition, actor, now),
            )
            if disposition == "TRUE_FRAUD":
                conn.execute(
                    """
                    INSERT INTO watchlist_indicators
                        (indicator, source, threat_score, indicator_type, domain, ip, confirmed_fraud, updated_at)
                    VALUES (?, 'investigator_feedback', 95.0, 'account_id', NULL, NULL, 1, ?)
                    ON CONFLICT(indicator) DO UPDATE SET
                        source='investigator_feedback',
                        threat_score=95.0,
                        confirmed_fraud=1,
                        updated_at=excluded.updated_at
                    """,
                    (account_id, now),
                )
            elif disposition == "FALSE_POSITIVE":
                conn.execute("DELETE FROM watchlist_indicators WHERE indicator = ?", (account_id,))
            conn.execute(
                "INSERT INTO audit_log (event_type, target, detail, created_at) VALUES (?, ?, ?, ?)",
                ("DISPOSITION", account_id, f"case_id={case_id} disposition={disposition}", now),
            )
        return {"case_id": case_id, "account_id": account_id, "disposition": disposition, "created_at": now}

    def get_account_override(self, account_id: str) -> dict[str, Any] | None:
        """Return live persistent override (`cleared` or watchlist entry) for an account."""
        if not account_id:
            return None
        with self._lock, closing(self._connect()) as conn:
            disp = conn.execute(
                "SELECT disposition FROM account_dispositions WHERE account_id = ?",
                (str(account_id),),
            ).fetchone()
            if disp and disp["disposition"] == "FALSE_POSITIVE":
                return {"cleared": True}
            return self.get_watchlist(account_id)

    def list_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent persistent audit log entries."""
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT event_type, target, detail, created_at FROM audit_log ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]


_DEFAULT_STORE: StateStore | None = None
_STORE_LOCK = threading.Lock()


def get_state_store() -> StateStore:
    """Return process-wide StateStore (re-creating if STATE_DB_PATH changed)."""
    global _DEFAULT_STORE
    target_path = os.environ.get("STATE_DB_PATH") or DEFAULT_DB_PATH
    with _STORE_LOCK:
        if _DEFAULT_STORE is None or _DEFAULT_STORE.db_path != target_path:
            _DEFAULT_STORE = StateStore(db_path=target_path)
        return _DEFAULT_STORE
