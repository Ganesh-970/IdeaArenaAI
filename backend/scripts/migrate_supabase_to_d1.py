"""One-time, read-only Supabase (PostgreSQL) -> Cloudflare D1 data migration tool.

Copies all 4 IdeaArena AI tables from Supabase PostgreSQL into Cloudflare D1
while preserving exact IDs, password hashes, evaluation JSON payloads, and
UTC ISO-8601 timestamps.

It NEVER modifies or deletes anything in Supabase.

Usage (Mode 1: direct from Supabase Postgres):
  pip install psycopg[binary]
  export SUPABASE_DATABASE_URL="postgresql://..."
  export CLOUDFLARE_ACCOUNT_ID="..."
  export CLOUDFLARE_D1_DATABASE_ID="..."
  export CLOUDFLARE_API_TOKEN="..."
  python backend/scripts/migrate_supabase_to_d1.py --from-postgres --backup supabase_backup.json

Usage (Mode 2: from a saved JSON backup):
  python backend/scripts/migrate_supabase_to_d1.py --from-json supabase_backup.json

Pass --dry-run to inspect row counts without writing to Cloudflare D1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Allow importing backend/d1_db.py regardless of current working directory.
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from d1_db import D1Client, iso_utc  # noqa: E402

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS user_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    cache_key TEXT NOT NULL,
    title TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS evaluations (
    cache_key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS password_reset_codes (
    email TEXT PRIMARY KEY,
    otp_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_sent_at TEXT NOT NULL,
    reset_token_hash TEXT,
    reset_expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_user_evaluations_user ON user_evaluations(user_id, created_at DESC);
"""

TABLES: list[tuple[str, list[str], str]] = [
    (
        "users",
        ["id", "name", "email", "password_hash", "role", "created_at"],
        """INSERT INTO users (id, name, email, password_hash, role, created_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
               name = excluded.name,
               email = excluded.email,
               password_hash = excluded.password_hash,
               role = excluded.role,
               created_at = excluded.created_at""",
    ),
    (
        "evaluations",
        ["cache_key", "title", "result_json", "created_at"],
        """INSERT INTO evaluations (cache_key, title, result_json, created_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(cache_key) DO UPDATE SET
               title = excluded.title,
               result_json = excluded.result_json,
               created_at = excluded.created_at""",
    ),
    (
        "user_evaluations",
        ["id", "user_id", "cache_key", "title", "result_json", "created_at"],
        """INSERT INTO user_evaluations (id, user_id, cache_key, title, result_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
               user_id = excluded.user_id,
               cache_key = excluded.cache_key,
               title = excluded.title,
               result_json = excluded.result_json,
               created_at = excluded.created_at""",
    ),
    (
        "password_reset_codes",
        [
            "email",
            "otp_hash",
            "expires_at",
            "attempts",
            "last_sent_at",
            "reset_token_hash",
            "reset_expires_at",
        ],
        """INSERT INTO password_reset_codes
           (email, otp_hash, expires_at, attempts, last_sent_at, reset_token_hash, reset_expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(email) DO UPDATE SET
               otp_hash = excluded.otp_hash,
               expires_at = excluded.expires_at,
               attempts = excluded.attempts,
               last_sent_at = excluded.last_sent_at,
               reset_token_hash = excluded.reset_token_hash,
               reset_expires_at = excluded.reset_expires_at""",
    ),
]


def _serialize_cell(value: Any) -> Any:
    if isinstance(value, datetime):
        return iso_utc(value)
    return value


def export_from_postgres(pg_url: str) -> dict[str, list[dict[str, Any]]]:
    try:
        import psycopg  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "psycopg is required for --from-postgres mode. "
            "Install it temporarily with: pip install 'psycopg[binary]'"
        ) from exc

    data: dict[str, list[dict[str, Any]]] = {}
    with psycopg.connect(pg_url) as conn:
        # Read-only session so Supabase is guaranteed untouched.
        conn.execute("SET TRANSACTION READ ONLY")
        for table_name, columns, _ in TABLES:
            exists = conn.execute(
                "SELECT to_regclass(%s)", (f"public.{table_name}",)
            ).fetchone()[0]
            if not exists:
                print(f"[skip] Table public.{table_name} does not exist in Postgres.")
                data[table_name] = []
                continue
            cols_sql = ", ".join(columns)
            rows = conn.execute(f"SELECT {cols_sql} FROM {table_name}").fetchall()
            data[table_name] = [
                {col: _serialize_cell(val) for col, val in zip(columns, row)}
                for row in rows
            ]
            print(f"[export] {table_name}: {len(data[table_name])} row(s)")
    return data


def import_to_d1(
    d1: D1Client, data: dict[str, list[dict[str, Any]]], batch_size: int = 25
) -> None:
    d1.execute_script(SCHEMA_SQL)

    for table_name, columns, insert_sql in TABLES:
        rows = data.get(table_name) or []
        if not rows:
            print(f"[import] {table_name}: 0 rows (skipped)")
            continue
        statements = [
            (insert_sql, [row.get(col) for col in columns])
            for row in rows
        ]
        for start in range(0, len(statements), batch_size):
            d1.execute_batch(statements[start : start + batch_size])
        d1_count = int(
            (d1.fetchone(f"SELECT COUNT(*) AS count FROM {table_name}") or {}).get(
                "count", 0
            )
        )
        status = "OK" if d1_count >= len(rows) else "MISMATCH"
        print(
            f"[import] {table_name}: source={len(rows)} row(s), "
            f"d1_total={d1_count} row(s) [{status}]"
        )
        if d1_count < len(rows):
            raise RuntimeError(
                f"Verification failed for {table_name}: expected at least {len(rows)}, got {d1_count}."
            )

    d1.execute_script("PRAGMA optimize;")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate IdeaArena AI data from Supabase Postgres to Cloudflare D1."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--from-postgres",
        action="store_true",
        help="Read directly from SUPABASE_DATABASE_URL (or DATABASE_URL).",
    )
    source.add_argument(
        "--from-json",
        type=Path,
        help="Load rows from a previously exported JSON backup file.",
    )
    parser.add_argument(
        "--backup",
        type=Path,
        default=None,
        help="Optional path to save a JSON backup when using --from-postgres.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Export and print counts without writing to Cloudflare D1.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=25,
        help="Statements per D1 REST batch request (default: 25).",
    )
    args = parser.parse_args()

    if args.from_postgres:
        pg_url = (
            os.getenv("SUPABASE_DATABASE_URL", "").strip()
            or os.getenv("DATABASE_URL", "").strip()
        )
        if not pg_url:
            raise SystemExit(
                "Set SUPABASE_DATABASE_URL (or DATABASE_URL) before running --from-postgres."
            )
        data = export_from_postgres(pg_url)
        if args.backup:
            args.backup.write_text(
                json.dumps(
                    {
                        "exported_at": datetime.now(timezone.utc).isoformat(),
                        "tables": data,
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            print(f"[backup] Saved backup to {args.backup}")
    else:
        raw = json.loads(args.from_json.read_text(encoding="utf-8"))
        data = raw.get("tables", raw) if isinstance(raw, dict) else {}
        for table_name, _, _ in TABLES:
            print(f"[load] {table_name}: {len(data.get(table_name) or [])} row(s)")

    if args.dry_run:
        print("[dry-run] Skipping Cloudflare D1 writes.")
        return

    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    database_id = os.getenv("CLOUDFLARE_D1_DATABASE_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not (account_id and database_id and api_token):
        raise SystemExit(
            "Set CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_D1_DATABASE_ID, and CLOUDFLARE_API_TOKEN."
        )

    d1 = D1Client(account_id, database_id, api_token)
    try:
        import_to_d1(d1, data, batch_size=max(1, args.batch_size))
    finally:
        d1.close()
    print("[done] Migration completed and verified.")


if __name__ == "__main__":
    main()
