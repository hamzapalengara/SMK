"""MySQL connection and small query helpers."""

from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Optional
import time

import mysql.connector

from .config import get_database_config


@contextmanager
def get_conn(autocommit: bool = False) -> Iterator[mysql.connector.MySQLConnection]:
    cfg = get_database_config()
    conn = None
    for attempt in range(1, 4):
        try:
            conn = mysql.connector.connect(
                host=cfg.host,
                port=cfg.port,
                database=cfg.database,
                user=cfg.user,
                password=cfg.password,
                connection_timeout=30,
                charset="utf8mb4",
                autocommit=autocommit,
            )
            break
        except mysql.connector.Error:
            if attempt == 3:
                raise
            time.sleep(1.5 * attempt)
    try:
        yield conn
    finally:
        if conn is not None:
            conn.close()


def fetch_all(sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(sql, params or {})
            return cursor.fetchall()
        finally:
            cursor.close()


def execute(sql: str, params: Optional[Dict[str, Any]] = None) -> int:
    with get_conn() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params or {})
            conn.commit()
            return cursor.rowcount
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()


def execute_many(sql: str, records: Iterable[Dict[str, Any]], batch_size: int = 500) -> int:
    records = list(records)
    if not records:
        return 0

    total = 0
    with get_conn() as conn:
        cursor = conn.cursor()
        try:
            for start in range(0, len(records), batch_size):
                batch = records[start : start + batch_size]
                cursor.executemany(sql, batch)
                conn.commit()
                total += len(batch)
            return total
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
