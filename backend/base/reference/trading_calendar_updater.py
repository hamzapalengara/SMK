"""Populate and refresh trading_calendar from inferred NSE sessions and base data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo
import argparse
import sys


for parent in Path(__file__).resolve().parents:
    if (parent / "core").exists():
        sys.path.insert(0, str(parent))
        break

from core.db import execute_many, fetch_all
from core.logging import get_logger
from core.run_tracking import track_data_load


log = get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
OPEN_TIME = time(9, 15)
CLOSE_TIME = time(15, 30)
DAILY_DUE_TIME = time(18, 55)
INTRADAY_FRESHNESS_MINUTES = 45
MIN_DAILY_ROWS = 2500


UPSERT_SQL = """
INSERT INTO trading_calendar (
    trade_date, exchange, is_trading_day, session_type,
    open_time, close_time, holiday_name,
    daily_data_status, intraday_status, source
) VALUES (
    %(trade_date)s, 'NSE', %(is_trading_day)s, %(session_type)s,
    %(open_time)s, %(close_time)s, %(holiday_name)s,
    %(daily_data_status)s, %(intraday_status)s, %(source)s
)
ON DUPLICATE KEY UPDATE
    is_trading_day = VALUES(is_trading_day),
    session_type = VALUES(session_type),
    open_time = VALUES(open_time),
    close_time = VALUES(close_time),
    holiday_name = VALUES(holiday_name),
    daily_data_status = VALUES(daily_data_status),
    intraday_status = VALUES(intraday_status),
    source = VALUES(source),
    updated_at = CURRENT_TIMESTAMP;
"""


@dataclass(frozen=True)
class IntradayState:
    row_count: int
    latest_dt: Optional[datetime]
    symbol_count: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh inferred NSE trading calendar statuses.")
    parser.add_argument("--days-back", type=int, default=30)
    parser.add_argument("--days-forward", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def ist_now() -> datetime:
    return datetime.now(IST)


def date_range(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def fetch_daily_counts(start: date, end: date) -> Dict[date, int]:
    rows = fetch_all(
        """
        SELECT trade_date, COUNT(*) AS row_count
        FROM nse_bhav_data
        WHERE trade_date BETWEEN %(start)s AND %(end)s
        GROUP BY trade_date
        """,
        {"start": start, "end": end},
    )
    return {row["trade_date"]: int(row["row_count"]) for row in rows}


def fetch_intraday_state(start: date, end: date) -> Dict[date, IntradayState]:
    rows = fetch_all(
        """
        SELECT DATE(dt) AS trade_date,
               COUNT(*) AS row_count,
               COUNT(DISTINCT symbol) AS symbol_count,
               MAX(dt) AS latest_dt
        FROM intraday_ohlcv
        WHERE tf = '5m'
          AND DATE(dt) BETWEEN %(start)s AND %(end)s
        GROUP BY DATE(dt)
        """,
        {"start": start, "end": end},
    )
    return {
        row["trade_date"]: IntradayState(
            row_count=int(row["row_count"] or 0),
            latest_dt=row["latest_dt"],
            symbol_count=int(row["symbol_count"] or 0),
        )
        for row in rows
    }


def is_weekend(value: date) -> bool:
    return value.weekday() >= 5


def daily_status(value: date, today: date, now_time: time, row_count: int) -> str:
    if row_count >= MIN_DAILY_ROWS:
        return "loaded"
    if is_weekend(value):
        return "closed"
    if value > today:
        return "future"
    if value == today and now_time < DAILY_DUE_TIME:
        return "pending"
    return "missing"


def intraday_status(value: date, now: datetime, state: Optional[IntradayState]) -> str:
    today = now.date()
    if is_weekend(value):
        return "closed"
    if value > today:
        return "future"

    row_count = state.row_count if state else 0
    latest_dt = state.latest_dt if state else None
    if value < today:
        return "loaded" if row_count > 0 else "missing"

    current_time = now.time()
    if current_time < time(9, 20):
        return "pending"
    if current_time > time(16, 0):
        return "loaded" if row_count > 0 else "missing"
    if not latest_dt:
        return "pending" if current_time < time(9, 40) else "delayed"

    latest_ist = latest_dt.replace(tzinfo=IST)
    age_minutes = (now - latest_ist).total_seconds() / 60
    if age_minutes <= INTRADAY_FRESHNESS_MINUTES:
        return "current"
    return "delayed"


def build_calendar_rows(start: date, end: date, now: datetime) -> List[dict]:
    daily_counts = fetch_daily_counts(start, end)
    intraday_states = fetch_intraday_state(start, end)

    rows: List[dict] = []
    for value in date_range(start, end):
        weekend = is_weekend(value)
        daily_count = daily_counts.get(value, 0)
        rows.append(
            {
                "trade_date": value,
                "is_trading_day": 0 if weekend else 1,
                "session_type": "closed" if weekend else "regular",
                "open_time": None if weekend else OPEN_TIME,
                "close_time": None if weekend else CLOSE_TIME,
                "holiday_name": "Weekend" if weekend else None,
                "daily_data_status": daily_status(value, now.date(), now.time(), daily_count),
                "intraday_status": intraday_status(value, now, intraday_states.get(value)),
                "source": "inferred_weekend_and_loaded_data",
            }
        )
    return rows


def main() -> int:
    args = parse_args()
    now = ist_now()
    start = now.date() - timedelta(days=args.days_back)
    end = now.date() + timedelta(days=args.days_forward)

    rows = build_calendar_rows(start=start, end=end, now=now)
    if args.dry_run:
        log.info("DRY RUN: prepared %d trading_calendar rows.", len(rows))
        for row in rows[-8:]:
            log.info("%s", row)
        return 0

    with track_data_load(
        pipeline_name="trading_calendar_updater",
        source_name="inferred_weekend_and_loaded_data",
        metadata={"days_back": args.days_back, "days_forward": args.days_forward},
    ) as run:
        written = execute_many(UPSERT_SQL, rows)
        run.set_counts(rows_fetched=len(rows), rows_inserted=written)
        log.info("Upserted %d trading_calendar rows.", written)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
