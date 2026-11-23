from __future__ import annotations

from datetime import UTC, datetime
from threading import RLock
from typing import Any, Protocol

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from service.models import PreferenceMap


class PreferenceStore(Protocol):
    def start(self) -> None: ...

    def close(self) -> None: ...

    def ready(self) -> bool: ...

    def get(self, customer_id: str) -> dict[str, Any] | None: ...

    def put(self, customer_id: str, preferences: PreferenceMap) -> dict[str, Any]: ...


class PostgresStore:
    def __init__(self, database_url: str) -> None:
        self._pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=20,
            open=False,
            kwargs={"row_factory": dict_row},
        )

    def start(self) -> None:
        self._pool.open()
        self._pool.wait(timeout=20)
        with self._pool.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS customer_preferences (
                    customer_id TEXT PRIMARY KEY,
                    preferences JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
                """
            )

    def close(self) -> None:
        self._pool.close()

    def ready(self) -> bool:
        with self._pool.connection() as connection:
            connection.execute("SELECT 1")
        return True

    def get(self, customer_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as connection:
            row = connection.execute(
                """
                SELECT customer_id, preferences, updated_at
                FROM customer_preferences
                WHERE customer_id = %s
                """,
                (customer_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "customer_id": row["customer_id"],
            "preferences": row["preferences"],
            "updated_at": row["updated_at"].isoformat(),
        }

    def put(self, customer_id: str, preferences: PreferenceMap) -> dict[str, Any]:
        updated_at = datetime.now(UTC)
        with self._pool.connection() as connection:
            row = connection.execute(
                """
                INSERT INTO customer_preferences (customer_id, preferences, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (customer_id) DO UPDATE
                SET preferences = EXCLUDED.preferences, updated_at = EXCLUDED.updated_at
                RETURNING customer_id, preferences, updated_at
                """,
                (customer_id, Jsonb(preferences), updated_at),
            ).fetchone()
        return {
            "customer_id": row["customer_id"],
            "preferences": row["preferences"],
            "updated_at": row["updated_at"].isoformat(),
        }


class MemoryStore:
    """In-memory store for isolated API tests; production uses PostgreSQL."""

    def __init__(self) -> None:
        self._records: dict[str, dict[str, Any]] = {}
        self._lock = RLock()

    def start(self) -> None:
        return None

    def close(self) -> None:
        return None

    def ready(self) -> bool:
        return True

    def get(self, customer_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(customer_id)
            return dict(record) if record is not None else None

    def put(self, customer_id: str, preferences: PreferenceMap) -> dict[str, Any]:
        record = {
            "customer_id": customer_id,
            "preferences": dict(preferences),
            "updated_at": datetime.now(UTC).isoformat(),
        }
        with self._lock:
            self._records[customer_id] = record
        return dict(record)
