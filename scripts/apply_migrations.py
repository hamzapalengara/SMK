"""
Apply SQL migrations to the configured MySQL database.

Usage:
    python scripts/apply_migrations.py scripts/migrations/001_create_signal_platform_tables.sql
    python scripts/apply_migrations.py scripts/migrations/*.sql
"""

from pathlib import Path
import argparse
import os
import re
import sys

import mysql.connector
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]


def split_sql(sql_text: str) -> list[str]:
    """Split simple migration SQL files on semicolons outside comments."""
    lines = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        lines.append(line)
    cleaned = "\n".join(lines)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def get_table_column_name(database: str) -> str:
    safe = re.sub(r"[^0-9A-Za-z_$]", "", database)
    return f"Tables_in_{safe}"


def connect():
    load_dotenv(ROOT / "backend" / ".env")
    load_dotenv(ROOT / ".env")
    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connection_timeout=30,
        charset="utf8mb4",
        autocommit=False,
    )


def apply_migration(cursor, conn, path: Path) -> None:
    sql_text = path.read_text(encoding="utf-8")
    statements = split_sql(sql_text)
    print(f"Applying {path} ({len(statements)} statements)")
    for statement in statements:
        cursor.execute(statement)
    conn.commit()
    print(f"Applied {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply MySQL migrations.")
    parser.add_argument("paths", nargs="+", help="SQL migration paths")
    args = parser.parse_args()

    paths = [Path(path) for path in args.paths]
    missing = [str(path) for path in paths if not path.exists()]
    if missing:
        print("Missing migration file(s): " + ", ".join(missing), file=sys.stderr)
        return 1

    conn = connect()
    cursor = conn.cursor(dictionary=True)
    try:
        for path in paths:
            apply_migration(cursor, conn, path)

        expected_tables = [
            "market_context",
            "feature_snapshots",
            "signal_candidates",
            "signal_audit",
            "data_load_runs",
            "trading_calendar",
            "market_index_ohlcv",
            "symbol_universe_membership",
            "corporate_announcements_raw",
            "corporate_actions",
            "data_quality_checks",
            "symbol_aliases",
            "market_news_raw",
            "event_symbol_links",
            "event_intelligence",
            "event_signal_features",
        ]
        cursor.execute(
            "SHOW TABLES WHERE "
            + get_table_column_name(os.environ["DB_NAME"])
            + " IN ("
            + ",".join(["%s"] * len(expected_tables))
            + ")",
            expected_tables,
        )
        found = sorted(next(iter(row.values())) for row in cursor.fetchall())
        print("Created/found tables:")
        for table in found:
            print(f"- {table}")

        missing_tables = sorted(set(expected_tables) - set(found))
        if missing_tables:
            print("Missing after migration: " + ", ".join(missing_tables), file=sys.stderr)
            return 1
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
