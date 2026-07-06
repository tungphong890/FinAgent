"""SQLite persistence: analysis history + final results (async, aiosqlite)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

import aiosqlite

from finagent.core.config import get_settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    company_name TEXT NOT NULL,
    company_code TEXT,
    industry TEXT,
    use_case TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',   -- running | completed | failed
    recommendation TEXT,
    confidence REAL,
    risk_level TEXT,
    report_paths TEXT,        -- JSON {"pdf": ..., "docx": ..., "md": ...}
    error TEXT,
    state_snapshot TEXT       -- JSON of the final state (without raw docs)
);
"""


class AnalysisStore:
    def __init__(self, db_path: Optional[str] = None) -> None:
        settings = get_settings()
        self.db_path = str(settings.resolve(db_path or settings.db_path))

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(_SCHEMA)
            await db.commit()

    async def create(self, analysis_id: str, company_name: str,
                     use_case: str, company_code: str = "",
                     industry: str = "") -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO analyses (id, created_at, company_name, company_code,"
                " industry, use_case) VALUES (?, ?, ?, ?, ?, ?)",
                (analysis_id, datetime.now(timezone.utc).isoformat(),
                 company_name, company_code, industry, use_case),
            )
            await db.commit()

    async def complete(self, analysis_id: str, recommendation: Optional[str],
                       confidence: Optional[float], risk_level: Optional[str],
                       report_paths: Optional[dict], state_snapshot: dict) -> None:
        # drop bulky raw content before persisting
        snapshot = {k: v for k, v in state_snapshot.items()
                    if k not in ("raw_documents",)}
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE analyses SET status='completed', recommendation=?,"
                " confidence=?, risk_level=?, report_paths=?, state_snapshot=?"
                " WHERE id=?",
                (recommendation, confidence, risk_level,
                 json.dumps(report_paths or {}, ensure_ascii=False),
                 json.dumps(snapshot, ensure_ascii=False, default=str),
                 analysis_id),
            )
            await db.commit()

    async def fail(self, analysis_id: str, error: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE analyses SET status='failed', error=? WHERE id=?",
                (error, analysis_id),
            )
            await db.commit()

    async def get(self, analysis_id: str) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM analyses WHERE id=?", (analysis_id,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT id, created_at, company_name, company_code, use_case,"
                " status, recommendation, confidence, risk_level"
                " FROM analyses ORDER BY created_at DESC LIMIT ?", (limit,))
            return [dict(r) for r in await cursor.fetchall()]
