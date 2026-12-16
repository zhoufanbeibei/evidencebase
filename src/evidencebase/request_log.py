from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


class RequestLogger:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS request_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                question TEXT NOT NULL,
                strategy TEXT NOT NULL,
                rewrite_strategy TEXT NOT NULL,
                latency_ms REAL NOT NULL,
                hit_count INTEGER NOT NULL,
                error TEXT
            )
            """
        )
        self.connection.commit()

    @classmethod
    def from_env(cls) -> "RequestLogger":
        return cls(Path(os.getenv("EVIDENCEBASE_LOG_DB", "data/observability/requests.db")))

    def record(
        self,
        question: str,
        strategy: str,
        rewrite_strategy: str,
        latency_ms: float,
        hit_count: int,
        error: str | None = None,
    ) -> None:
        with self.lock:
            self.connection.execute(
                """
                INSERT INTO request_logs
                (created_at, question, strategy, rewrite_strategy, latency_ms, hit_count, error)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(),
                    question,
                    strategy,
                    rewrite_strategy,
                    latency_ms,
                    hit_count,
                    error,
                ),
            )
            self.connection.commit()

    def summary(self) -> list[dict]:
        with self.lock:
            rows = self.connection.execute(
                """
                SELECT strategy, COUNT(*), AVG(latency_ms), AVG(hit_count)
                FROM request_logs GROUP BY strategy ORDER BY strategy
                """
            ).fetchall()
        return [
            {
                "strategy": row[0],
                "request_count": row[1],
                "mean_latency_ms": row[2],
                "mean_hit_count": row[3],
            }
            for row in rows
        ]

    def recent(self, limit: int = 20) -> list[dict]:
        with self.lock:
            rows = self.connection.execute(
                """
                SELECT created_at, strategy, rewrite_strategy, latency_ms, hit_count, error
                FROM request_logs ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "created_at": row[0],
                "strategy": row[1],
                "rewrite_strategy": row[2],
                "latency_ms": row[3],
                "hit_count": row[4],
                "error": row[5],
            }
            for row in rows
        ]

    def close(self) -> None:
        self.connection.close()
