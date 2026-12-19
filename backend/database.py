"""SQLite persistence layer for cameras, alerts, review_actions, daily_reports, and system_settings."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

from backend.config import (
    ALERT_SOURCES,
    DATA_DIR,
    DB_PATH,
    DEFAULT_LOCAL_AI_ENDPOINT,
    STATUS_LABELS,
)


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


@contextmanager
def get_conn(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """Create normalized tables if they do not exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cameras (
                camera_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                zone TEXT NOT NULL,
                landmark TEXT NOT NULL,
                map_x REAL NOT NULL,
                map_y REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'online',
                fov_angle REAL NOT NULL DEFAULT 0,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alerts (
                alert_id TEXT PRIMARY KEY,
                source_code TEXT NOT NULL,
                source_name TEXT NOT NULL,
                camera_id TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'medium',
                confidence REAL NOT NULL DEFAULT 0.80,
                status TEXT NOT NULL DEFAULT 'pending',
                screenshot_path TEXT NOT NULL,
                triggered_at TEXT NOT NULL,
                first_reviewed_at TEXT,
                resolved_at TEXT,
                last_operator_id TEXT,
                last_note TEXT NOT NULL DEFAULT '',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (camera_id) REFERENCES cameras(camera_id)
            );

            CREATE INDEX IF NOT EXISTS idx_alerts_triggered_at ON alerts(triggered_at);
            CREATE INDEX IF NOT EXISTS idx_alerts_camera_id ON alerts(camera_id);
            CREATE INDEX IF NOT EXISTS idx_alerts_source_code ON alerts(source_code);
            CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);

            CREATE TABLE IF NOT EXISTS review_actions (
                action_id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_id TEXT NOT NULL,
                from_status TEXT NOT NULL,
                to_status TEXT NOT NULL,
                operator_id TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                disposal_measure TEXT NOT NULL DEFAULT '',
                acted_at TEXT NOT NULL,
                audit_hash TEXT NOT NULL,
                FOREIGN KEY (alert_id) REFERENCES alerts(alert_id)
            );

            CREATE INDEX IF NOT EXISTS idx_review_actions_alert_id ON review_actions(alert_id);

            CREATE TABLE IF NOT EXISTS daily_reports (
                report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_date TEXT NOT NULL,
                generated_by TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                ai_polished INTEGER NOT NULL DEFAULT 0,
                ai_status_note TEXT NOT NULL DEFAULT '',
                summary_json TEXT NOT NULL,
                markdown_content TEXT NOT NULL,
                html_content TEXT NOT NULL,
                csv_content TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_daily_reports_date ON daily_reports(report_date);

            CREATE TABLE IF NOT EXISTS system_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )

        # Ensure default settings exist
        defaults = {
            "module_08_enabled": "false",
            "ai_polish_enabled": "false",
            "ai_local_endpoint": DEFAULT_LOCAL_AI_ENDPOINT,
            "ai_local_model": "qwen2.5:7b",
            "default_operator_id": "ZB-01",
        }
        ts = now_str()
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO system_settings(key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, ts),
            )


def get_settings(db_path: Optional[Path] = None) -> Dict[str, Any]:
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM system_settings").fetchall()
    raw = {r["key"]: r["value"] for r in rows}
    return {
        "module_08_enabled": raw.get("module_08_enabled", "false").lower() == "true",
        "ai_polish_enabled": raw.get("ai_polish_enabled", "false").lower() == "true",
        "ai_local_endpoint": raw.get("ai_local_endpoint", DEFAULT_LOCAL_AI_ENDPOINT),
        "ai_local_model": raw.get("ai_local_model", "qwen2.5:7b"),
        "default_operator_id": raw.get("default_operator_id", "ZB-01"),
    }


def update_settings(updates: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    ts = now_str()
    with get_conn(db_path) as conn:
        for k, v in updates.items():
            if v is None:
                continue
            str_val = str(v).lower() if isinstance(v, bool) else str(v)
            conn.execute(
                """
                INSERT INTO system_settings(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (k, str_val, ts),
            )
    return get_settings(db_path)


def compute_audit_hash(
    alert_id: str,
    from_status: str,
    to_status: str,
    operator_id: str,
    note: str,
    acted_at: str,
    prev_hash: str = "GENESIS",
) -> str:
    """Compute chained SHA-256 audit hash for tamper-evident review records."""
    import hashlib

    payload = f"{prev_hash}|{alert_id}|{from_status}|{to_status}|{operator_id}|{note}|{acted_at}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def serialize_alert(row: sqlite3.Row, actions: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    meta = {}
    try:
        meta = json.loads(row["metadata_json"] or "{}")
    except Exception:
        meta = {}
    src = ALERT_SOURCES.get(row["source_code"], {})
    item = {
        "alert_id": row["alert_id"],
        "source_code": row["source_code"],
        "source_name": row["source_name"],
        "source_short_name": src.get("short_name", f"#{row['source_code']}"),
        "source_category": src.get("category", "通用提示"),
        "source_color": src.get("color", "#3b82f6"),
        "camera_id": row["camera_id"],
        "camera_name": row["camera_name"] if "camera_name" in row.keys() else "",
        "camera_zone": row["camera_zone"] if "camera_zone" in row.keys() else "",
        "camera_landmark": row["camera_landmark"] if "camera_landmark" in row.keys() else "",
        "map_x": row["map_x"] if "map_x" in row.keys() else None,
        "map_y": row["map_y"] if "map_y" in row.keys() else None,
        "title": row["title"],
        "summary": row["summary"],
        "severity": row["severity"],
        "confidence": row["confidence"],
        "status": row["status"],
        "status_label": STATUS_LABELS.get(row["status"], row["status"]),
        "screenshot_path": row["screenshot_path"],
        "triggered_at": row["triggered_at"],
        "first_reviewed_at": row["first_reviewed_at"],
        "resolved_at": row["resolved_at"],
        "last_operator_id": row["last_operator_id"],
        "last_note": row["last_note"],
        "metadata": meta,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if actions is not None:
        item["review_actions"] = actions
    return item


def get_review_actions(alert_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT action_id, alert_id, from_status, to_status, operator_id, note,
                   disposal_measure, acted_at, audit_hash
            FROM review_actions
            WHERE alert_id = ?
            ORDER BY action_id ASC
            """,
            (alert_id,),
        ).fetchall()
    return [
        {
            "action_id": r["action_id"],
            "alert_id": r["alert_id"],
            "from_status": r["from_status"],
            "from_status_label": STATUS_LABELS.get(r["from_status"], r["from_status"]),
            "to_status": r["to_status"],
            "to_status_label": STATUS_LABELS.get(r["to_status"], r["to_status"]),
            "operator_id": r["operator_id"],
            "note": r["note"],
            "disposal_measure": r["disposal_measure"],
            "acted_at": r["acted_at"],
            "audit_hash": r["audit_hash"],
        }
        for r in rows
    ]


def record_review_action(
    alert_id: str,
    to_status: str,
    operator_id: str,
    note: str = "",
    disposal_measure: str = "",
    acted_at: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Atomically transition an alert's status and append an immutable audit log entry."""
    ts = acted_at or now_str()
    with get_conn(db_path) as conn:
        alert_row = conn.execute(
            "SELECT alert_id, status, first_reviewed_at, resolved_at FROM alerts WHERE alert_id = ?",
            (alert_id,),
        ).fetchone()
        if not alert_row:
            raise KeyError(f"Alert {alert_id} not found")

        from_status = alert_row["status"]
        prev_row = conn.execute(
            "SELECT audit_hash FROM review_actions WHERE alert_id = ? ORDER BY action_id DESC LIMIT 1",
            (alert_id,),
        ).fetchone()
        prev_hash = prev_row["audit_hash"] if prev_row else "GENESIS"
        audit_hash = compute_audit_hash(
            alert_id=alert_id,
            from_status=from_status,
            to_status=to_status,
            operator_id=operator_id,
            note=note,
            acted_at=ts,
            prev_hash=prev_hash,
        )

        cur = conn.execute(
            """
            INSERT INTO review_actions(
                alert_id, from_status, to_status, operator_id, note, disposal_measure, acted_at, audit_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (alert_id, from_status, to_status, operator_id, note, disposal_measure, ts, audit_hash),
        )
        action_id = cur.lastrowid

        first_reviewed_at = alert_row["first_reviewed_at"] or ts
        resolved_at = alert_row["resolved_at"]
        if to_status == "resolved":
            resolved_at = ts

        conn.execute(
            """
            UPDATE alerts
            SET status = ?,
                first_reviewed_at = ?,
                resolved_at = ?,
                last_operator_id = ?,
                last_note = ?,
                updated_at = ?
            WHERE alert_id = ?
            """,
            (to_status, first_reviewed_at, resolved_at, operator_id, note, ts, alert_id),
        )

    return {
        "action_id": action_id,
        "alert_id": alert_id,
        "from_status": from_status,
        "to_status": to_status,
        "operator_id": operator_id,
        "note": note,
        "disposal_measure": disposal_measure,
        "acted_at": ts,
        "audit_hash": audit_hash,
    }
