"""Cloudflare D1 HTTP API database client for IdeaArena AI.

Replaces PostgreSQL (psycopg) with Cloudflare D1 (serverless SQLite on the
free plan, never pauses for inactivity) using httpx, which is already a core
backend dependency.

Required environment variables:
  - CLOUDFLARE_ACCOUNT_ID
  - CLOUDFLARE_D1_DATABASE_ID
  - CLOUDFLARE_API_TOKEN  (scoped to Account > D1 > Edit)
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Any, Iterable, Sequence

import httpx

D1_API_BASE = "https://api.cloudflare.com/client/v4"
_DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=10.0)


class D1Error(RuntimeError):
    """Raised when a Cloudflare D1 API request fails."""


class D1IntegrityError(D1Error):
    """Raised on SQLite constraint violations (UNIQUE, CHECK, FOREIGN KEY)."""


def _get_config() -> tuple[str, str, str]:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    database_id = os.getenv("CLOUDFLARE_D1_DATABASE_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()

    missing = [
        name
        for name, value in (
            ("CLOUDFLARE_ACCOUNT_ID", account_id),
            ("CLOUDFLARE_D1_DATABASE_ID", database_id),
            ("CLOUDFLARE_API_TOKEN", api_token),
        )
        if not value
    ]
    if missing:
        raise RuntimeError(
            "Missing Cloudflare D1 environment variable(s): "
            + ", ".join(missing)
            + ". Set them in your environment before starting IdeaArena."
        )
    return account_id, database_id, api_token


def iso_utc(dt: datetime | None = None) -> str:
    """Format a datetime as a canonical UTC ISO-8601 string."""
    value = dt or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(value: Any) -> datetime:
    """Parse an ISO-8601 or SQLite UTC timestamp string into aware UTC datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    elif " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_param(value: Any) -> Any:
    if isinstance(value, datetime):
        return iso_utc(value)
    if isinstance(value, bool):
        return 1 if value else 0
    return value


def _is_integrity_error(message: str) -> bool:
    lowered = message.lower()
    return any(
        needle in lowered
        for needle in (
            "unique constraint failed",
            "primary key constraint failed",
            "foreign key constraint failed",
            "check constraint failed",
            "not null constraint failed",
        )
    )


class D1Client:
    """Thin synchronous client over the Cloudflare D1 REST /query endpoint."""

    def __init__(self, account_id: str, database_id: str, api_token: str):
        self.account_id = account_id
        self.database_id = database_id
        self.query_url = (
            f"{D1_API_BASE}/accounts/{account_id}/d1/database/{database_id}/query"
        )
        self._api_token = api_token
        self._client = httpx.Client(
            timeout=_DEFAULT_TIMEOUT,
            headers={
                "Authorization": f"Bearer {self._api_token}",
                "Content-Type": "application/json",
            },
        )
        self._lock = threading.Lock()

    def _post(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            with self._lock:
                response = self._client.post(self.query_url, json=payload)
        except httpx.HTTPError as exc:
            raise D1Error(f"Could not reach Cloudflare D1 API: {exc}") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise D1Error(
                f"Cloudflare D1 returned HTTP {response.status_code} with a non-JSON body."
            ) from exc

        errors = data.get("errors") or []
        if response.status_code >= 400 or not data.get("success", False):
            message = "; ".join(
                str(err.get("message", err)) for err in errors
            ) or f"HTTP {response.status_code}"
            if _is_integrity_error(message):
                raise D1IntegrityError(message)
            raise D1Error(f"Cloudflare D1 query failed: {message}")

        results = data.get("result") or []
        for entry in results:
            if not entry.get("success", True):
                err_msg = str(entry.get("error", "Unknown D1 SQL error"))
                if _is_integrity_error(err_msg):
                    raise D1IntegrityError(err_msg)
                raise D1Error(f"Cloudflare D1 SQL error: {err_msg}")
        return results

    def execute(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any]:
        payload: dict[str, Any] = {"sql": sql}
        if params:
            payload["params"] = [_normalize_param(p) for p in params]
        results = self._post(payload)
        return results[0] if results else {"results": [], "meta": {}}

    def execute_script(self, sql: str) -> list[dict[str, Any]]:
        return self._post({"sql": sql})

    def execute_batch(
        self, statements: Iterable[tuple[str, Sequence[Any]]]
    ) -> list[dict[str, Any]]:
        batch = []
        for sql, params in statements:
            item: dict[str, Any] = {"sql": sql}
            if params:
                item["params"] = [_normalize_param(p) for p in params]
            batch.append(item)
        if not batch:
            return []
        return self._post({"batch": batch})

    def fetchone(
        self, sql: str, params: Sequence[Any] = ()
    ) -> dict[str, Any] | None:
        rows = self.execute(sql, params).get("results") or []
        return rows[0] if rows else None

    def fetchall(
        self, sql: str, params: Sequence[Any] = ()
    ) -> list[dict[str, Any]]:
        return self.execute(sql, params).get("results") or []

    def close(self) -> None:
        self._client.close()


_singleton_client: D1Client | None = None
_singleton_lock = threading.Lock()


def get_d1() -> D1Client:
    """Return the shared D1Client instance configured from environment variables."""
    global _singleton_client
    if _singleton_client is None:
        with _singleton_lock:
            if _singleton_client is None:
                account_id, database_id, api_token = _get_config()
                _singleton_client = D1Client(account_id, database_id, api_token)
    return _singleton_client
