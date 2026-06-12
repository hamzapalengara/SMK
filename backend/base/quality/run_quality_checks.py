"""Run base-layer quality checks and persist results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo
import argparse
import json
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
DAILY_DUE_TIME = time(18, 55)
MARKET_OPEN_TIME = time(9, 15)
REAL_BAR_START_TIME = time(9, 20)
MARKET_CLOSE_TIME = time(15, 30)
INTRADAY_FIRST_BAR_GRACE = time(9, 40)
INTRADAY_FRESHNESS_MINUTES = 45
MIN_DAILY_ROWS = 2500
MIN_EQ_ROWS = 1200
MAX_DELIVERY_NULL_RATE = 0.10
MIN_INDEX_COUNT = 6
MIN_INTRADAY_COMPLETE_SYMBOLS = 450
NEWS_REFRESH_MAX_AGE_MINUTES = 75
MIN_MARKET_NEWS_24H = 5
MIN_MARKET_NEWS_SOURCES_24H = 2
ANNOUNCEMENT_REFRESH_MAX_AGE_MINUTES = 20
OFFICIAL_EVENT_START_TIME = time(8, 0)
OFFICIAL_EVENT_END_TIME = time(20, 0)
MIN_OFFICIAL_ANNOUNCEMENTS_24H = 1
MIN_EVENT_INTELLIGENCE_24H = 1
MIN_EVENT_SIGNAL_FEATURES_24H = 1
EVENT_STRATEGY_RUN_MAX_AGE_HOURS = 24


INSERT_SQL = """
INSERT INTO data_quality_checks (
    check_dt, trade_date, table_name, check_name, status,
    severity, rows_checked, failed_count, summary, details_json
) VALUES (
    %(check_dt)s, %(trade_date)s, %(table_name)s, %(check_name)s, %(status)s,
    %(severity)s, %(rows_checked)s, %(failed_count)s, %(summary)s, %(details_json)s
)
"""


@dataclass
class QualityResult:
    table_name: str
    check_name: str
    status: str
    severity: str
    summary: str
    trade_date: Optional[date] = None
    rows_checked: Optional[int] = None
    failed_count: Optional[int] = None
    details: Dict[str, Any] = field(default_factory=dict)

    def to_record(self, check_dt: datetime) -> dict:
        return {
            "check_dt": check_dt.replace(tzinfo=None),
            "trade_date": self.trade_date,
            "table_name": self.table_name,
            "check_name": self.check_name,
            "status": self.status,
            "severity": self.severity,
            "rows_checked": self.rows_checked,
            "failed_count": self.failed_count,
            "summary": self.summary,
            "details_json": json.dumps(self.details, default=json_default),
        }


def json_default(value: Any) -> str:
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    return str(value)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run base-layer data quality checks.")
    parser.add_argument("--scope", choices=["all", "daily", "intraday", "news"], default="all")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def now_ist() -> datetime:
    return datetime.now(IST)


def is_weekend(value: date) -> bool:
    return value.weekday() >= 5


def previous_business_day(value: date) -> date:
    current = value - timedelta(days=1)
    while is_weekend(current):
        current -= timedelta(days=1)
    return current


def expected_daily_date(now: datetime) -> date:
    today = now.date()
    if is_weekend(today):
        return previous_business_day(today)
    if now.time() >= DAILY_DUE_TIME:
        return today
    return previous_business_day(today)


def fetch_one(sql: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rows = fetch_all(sql, params)
    return rows[0] if rows else {}


def status_result(ok: bool, pending: bool = False) -> tuple[str, str]:
    if ok:
        return "pass", "info"
    if pending:
        return "pending", "info"
    return "fail", "critical"


def check_calendar_window(now: datetime) -> QualityResult:
    start = now.date() - timedelta(days=7)
    end = now.date() + timedelta(days=7)
    row = fetch_one(
        """
        SELECT COUNT(*) AS row_count
        FROM trading_calendar
        WHERE exchange = 'NSE'
          AND trade_date BETWEEN %(start)s AND %(end)s
        """,
        {"start": start, "end": end},
    )
    row_count = int(row.get("row_count") or 0)
    ok = row_count >= 10
    status, severity = status_result(ok)
    return QualityResult(
        table_name="trading_calendar",
        check_name="calendar_window_populated",
        status=status,
        severity=severity,
        rows_checked=row_count,
        failed_count=0 if ok else 1,
        summary=f"Trading calendar rows in +/-7 day window: {row_count}.",
        details={"start": start, "end": end},
    )


def check_daily_bhavcopy(now: datetime) -> QualityResult:
    expected = expected_daily_date(now)
    row = fetch_one(
        """
        SELECT MAX(trade_date) AS latest_trade_date
        FROM nse_bhav_data
        """
    )
    latest = row.get("latest_trade_date")
    count_row = fetch_one(
        """
        SELECT COUNT(*) AS row_count
        FROM nse_bhav_data
        WHERE trade_date = %(trade_date)s
        """,
        {"trade_date": latest},
    )
    row_count = int(count_row.get("row_count") or 0)
    ok = latest is not None and latest >= expected and row_count >= MIN_DAILY_ROWS
    pending = now.time() < DAILY_DUE_TIME and latest == previous_business_day(now.date())
    status, severity = status_result(ok, pending=pending)
    return QualityResult(
        table_name="nse_bhav_data",
        check_name="daily_bhavcopy_current",
        trade_date=latest,
        status=status,
        severity=severity,
        rows_checked=row_count,
        failed_count=0 if ok or pending else 1,
        summary=f"Latest daily bhavcopy date is {latest}; expected at least {expected}.",
        details={"expected_trade_date": expected, "min_rows": MIN_DAILY_ROWS, "daily_due_time": str(DAILY_DUE_TIME)},
    )


def check_delivery_fields(now: datetime) -> QualityResult:
    expected = expected_daily_date(now)
    row = fetch_one(
        """
        SELECT COUNT(*) AS eq_rows,
               SUM(CASE WHEN deliv_qty IS NULL OR deliv_per IS NULL THEN 1 ELSE 0 END) AS missing_delivery
        FROM nse_bhav_data
        WHERE trade_date = %(trade_date)s
          AND series = 'EQ'
        """,
        {"trade_date": expected},
    )
    eq_rows = int(row.get("eq_rows") or 0)
    missing = int(row.get("missing_delivery") or 0)
    null_rate = missing / eq_rows if eq_rows else 1.0
    pending = now.time() < DAILY_DUE_TIME and eq_rows == 0
    ok = eq_rows >= MIN_EQ_ROWS and null_rate <= MAX_DELIVERY_NULL_RATE
    status, severity = status_result(ok, pending=pending)
    return QualityResult(
        table_name="nse_bhav_data",
        check_name="delivery_fields_available",
        trade_date=expected,
        status=status,
        severity=severity,
        rows_checked=eq_rows,
        failed_count=missing,
        summary=f"Delivery data missing for {missing}/{eq_rows} EQ rows on {expected}.",
        details={"max_null_rate": MAX_DELIVERY_NULL_RATE, "actual_null_rate": round(null_rate, 4)},
    )


def check_market_index_daily(now: datetime) -> QualityResult:
    expected = expected_daily_date(now)
    row = fetch_one(
        """
        SELECT COUNT(DISTINCT index_symbol) AS index_count,
               COUNT(*) AS row_count,
               MAX(trade_date) AS latest_trade_date
        FROM market_index_ohlcv
        WHERE timeframe = '1d'
          AND trade_date >= %(expected)s
        """,
        {"expected": expected},
    )
    index_count = int(row.get("index_count") or 0)
    row_count = int(row.get("row_count") or 0)
    latest = row.get("latest_trade_date")
    pending = now.time() < DAILY_DUE_TIME and latest == previous_business_day(now.date())
    ok = index_count >= MIN_INDEX_COUNT
    status, severity = status_result(ok, pending=pending)
    return QualityResult(
        table_name="market_index_ohlcv",
        check_name="daily_index_data_current",
        trade_date=latest,
        status=status,
        severity=severity,
        rows_checked=row_count,
        failed_count=0 if ok or pending else 1,
        summary=f"{index_count} daily index symbols available for {expected} or later.",
        details={"expected_trade_date": expected, "min_index_count": MIN_INDEX_COUNT},
    )


def check_intraday_freshness(now: datetime) -> QualityResult:
    today = now.date()
    row = fetch_one(
        """
        SELECT COUNT(*) AS row_count,
               COUNT(DISTINCT symbol) AS symbol_count,
               MAX(dt) AS latest_dt
        FROM intraday_ohlcv
        WHERE tf = '5m'
          AND DATE(dt) = %(today)s
        """,
        {"today": today},
    )
    row_count = int(row.get("row_count") or 0)
    symbol_count = int(row.get("symbol_count") or 0)
    latest_dt = row.get("latest_dt")
    bar_rows = fetch_all(
        """
        SELECT dt, COUNT(DISTINCT symbol) AS symbol_count
        FROM intraday_ohlcv
        WHERE tf = '5m'
          AND DATE(dt) = %(today)s
        GROUP BY dt
        ORDER BY dt DESC
        LIMIT 20
        """,
        {"today": today},
    )
    latest_any = bar_rows[0] if bar_rows else None
    latest_complete = next(
        (bar for bar in bar_rows if int(bar["symbol_count"] or 0) >= MIN_INTRADAY_COMPLETE_SYMBOLS),
        None,
    )

    if is_weekend(today):
        return QualityResult(
            table_name="intraday_ohlcv",
            check_name="intraday_freshness",
            trade_date=today,
            status="pass",
            severity="info",
            rows_checked=row_count,
            failed_count=0,
            summary="Weekend; intraday data is not expected.",
            details={"latest_dt": latest_dt, "symbol_count": symbol_count},
        )

    current_time = now.time()
    if current_time < REAL_BAR_START_TIME:
        return QualityResult(
            table_name="intraday_ohlcv",
            check_name="intraday_freshness",
            trade_date=today,
            status="pending",
            severity="info",
            rows_checked=row_count,
            failed_count=0,
            summary="Market real bars are not expected before 09:20 IST.",
            details={"latest_dt": latest_dt, "symbol_count": symbol_count},
        )

    if not latest_dt:
        pending = current_time < INTRADAY_FIRST_BAR_GRACE
        return QualityResult(
            table_name="intraday_ohlcv",
            check_name="intraday_freshness",
            trade_date=today,
            status="pending" if pending else "warn",
            severity="info" if pending else "warning",
            rows_checked=row_count,
            failed_count=0 if pending else 1,
            summary="No intraday bars stored yet for today.",
            details={"first_bar_grace": str(INTRADAY_FIRST_BAR_GRACE), "symbol_count": symbol_count},
        )

    if not latest_complete:
        pending = current_time < INTRADAY_FIRST_BAR_GRACE
        return QualityResult(
            table_name="intraday_ohlcv",
            check_name="intraday_freshness",
            trade_date=today,
            status="pending" if pending else "warn",
            severity="info" if pending else "warning",
            rows_checked=row_count,
            failed_count=0 if pending else 1,
            summary="No sufficiently complete intraday 5m bar is available yet.",
            details={
                "latest_any_dt": latest_any["dt"] if latest_any else None,
                "latest_any_symbol_count": int(latest_any["symbol_count"] or 0) if latest_any else 0,
                "min_complete_symbols": MIN_INTRADAY_COMPLETE_SYMBOLS,
            },
        )

    latest_complete_dt = latest_complete["dt"]
    latest_ist = latest_complete_dt.replace(tzinfo=IST)
    age_minutes = (now - latest_ist).total_seconds() / 60
    during_market = MARKET_OPEN_TIME <= current_time <= time(15, 45)
    ok = symbol_count >= MIN_INTRADAY_COMPLETE_SYMBOLS and (
        not during_market or age_minutes <= INTRADAY_FRESHNESS_MINUTES
    )
    status = "pass" if ok else "warn"
    severity = "info" if ok else "warning"
    latest_any_dt = latest_any["dt"] if latest_any else latest_dt
    latest_any_symbols = int(latest_any["symbol_count"] or 0) if latest_any else symbol_count
    partial_note = ""
    if latest_any_dt and latest_any_dt != latest_complete_dt:
        partial_note = f" Latest partial bar is {latest_any_dt} with {latest_any_symbols} symbols."
    return QualityResult(
        table_name="intraday_ohlcv",
        check_name="intraday_freshness",
        trade_date=today,
        status=status,
        severity=severity,
        rows_checked=row_count,
        failed_count=0 if ok else 1,
        summary=(
            f"Latest complete 5m bar is {latest_complete_dt}; "
            f"{symbol_count} symbols have bars today.{partial_note}"
        ),
        details={
            "age_minutes": round(age_minutes, 1),
            "freshness_limit_minutes": INTRADAY_FRESHNESS_MINUTES,
            "min_complete_symbols": MIN_INTRADAY_COMPLETE_SYMBOLS,
            "latest_any_dt": latest_any_dt,
            "latest_any_symbol_count": latest_any_symbols,
            "latest_complete_symbol_count": int(latest_complete["symbol_count"] or 0),
        },
    )


def check_news_refresh_recent(now: datetime) -> QualityResult:
    since = datetime.utcnow() - timedelta(minutes=NEWS_REFRESH_MAX_AGE_MINUTES)
    row = fetch_one(
        """
        SELECT COUNT(*) AS success_count,
               MAX(started_at) AS latest_started_at
        FROM data_load_runs
        WHERE pipeline_name IN (
            'scheduler_news_refresh',
            'stock_news_fetcher',
            'scheduler_stock_specific_news_refresh'
        )
          AND status = 'success'
          AND started_at >= %(since)s
        """,
        {"since": since},
    )
    success_count = int(row.get("success_count") or 0)
    ok = success_count > 0
    return QualityResult(
        table_name="data_load_runs",
        check_name="news_refresh_recent_success",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=success_count,
        failed_count=0 if ok else 1,
        summary=f"Successful news refresh runs in last {NEWS_REFRESH_MAX_AGE_MINUTES} minutes: {success_count}.",
        details={"since": since, "latest_started_at": row.get("latest_started_at")},
    )


def official_event_window_active(now: datetime) -> bool:
    return now.weekday() < 5 and OFFICIAL_EVENT_START_TIME <= now.time() <= OFFICIAL_EVENT_END_TIME


def check_official_announcements_refresh_recent(now: datetime) -> QualityResult:
    since = datetime.utcnow() - timedelta(minutes=ANNOUNCEMENT_REFRESH_MAX_AGE_MINUTES)
    row = fetch_one(
        """
        SELECT COUNT(*) AS success_count,
               MAX(started_at) AS latest_started_at
        FROM data_load_runs
        WHERE pipeline_name = 'corporate_announcements_fetcher'
          AND status = 'success'
          AND started_at >= %(since)s
        """,
        {"since": since},
    )
    success_count = int(row.get("success_count") or 0)
    active_window = official_event_window_active(now)
    ok = success_count > 0 or not active_window
    return QualityResult(
        table_name="data_load_runs",
        check_name="official_announcements_refresh_recent",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=success_count,
        failed_count=0 if ok else 1,
        summary=(
            f"Successful official announcement refresh runs in last "
            f"{ANNOUNCEMENT_REFRESH_MAX_AGE_MINUTES} minutes: {success_count}."
        ),
        details={
            "since": since,
            "latest_started_at": row.get("latest_started_at"),
            "active_window": active_window,
            "window_start": str(OFFICIAL_EVENT_START_TIME),
            "window_end": str(OFFICIAL_EVENT_END_TIME),
        },
    )


def check_official_announcements_coverage(now: datetime) -> QualityResult:
    row = fetch_one(
        """
        SELECT COUNT(*) AS row_count,
               COUNT(DISTINCT symbol) AS symbol_count,
               COUNT(DISTINCT source) AS source_count,
               MAX(announcement_dt) AS latest_announcement_dt,
               MAX(fetched_at) AS latest_fetched_at
        FROM corporate_announcements_raw
        WHERE source IN ('NSE', 'BSE')
          AND fetched_at >= UTC_TIMESTAMP() - INTERVAL 24 HOUR
        """
    )
    row_count = int(row.get("row_count") or 0)
    symbol_count = int(row.get("symbol_count") or 0)
    source_count = int(row.get("source_count") or 0)
    active_window = official_event_window_active(now)
    ok = row_count >= MIN_OFFICIAL_ANNOUNCEMENTS_24H or not active_window
    return QualityResult(
        table_name="corporate_announcements_raw",
        check_name="official_announcements_coverage_24h",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=row_count,
        failed_count=0 if ok else 1,
        summary=(
            f"Official NSE/BSE announcement rows captured in last 24h: "
            f"{row_count} across {symbol_count} symbols and {source_count} sources."
        ),
        details={
            "min_official_announcements_24h": MIN_OFFICIAL_ANNOUNCEMENTS_24H,
            "source_count": source_count,
            "latest_announcement_dt": row.get("latest_announcement_dt"),
            "latest_fetched_at": row.get("latest_fetched_at"),
            "active_window": active_window,
        },
    )


def check_market_news_coverage(now: datetime) -> QualityResult:
    row = fetch_one(
        """
        SELECT COUNT(*) AS row_count,
               COUNT(DISTINCT source) AS source_count,
               MAX(published_at) AS latest_published_at,
               MAX(created_at) AS latest_created_at
        FROM stock_news
        WHERE symbol IS NULL
          AND published_at >= UTC_TIMESTAMP() - INTERVAL 24 HOUR
        """
    )
    row_count = int(row.get("row_count") or 0)
    source_count = int(row.get("source_count") or 0)
    ok = row_count >= MIN_MARKET_NEWS_24H and source_count >= MIN_MARKET_NEWS_SOURCES_24H
    return QualityResult(
        table_name="stock_news",
        check_name="market_news_coverage_24h",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=row_count,
        failed_count=0 if ok else 1,
        summary=f"Market news rows in last 24h: {row_count} across {source_count} sources.",
        details={
            "min_market_news_24h": MIN_MARKET_NEWS_24H,
            "min_market_news_sources_24h": MIN_MARKET_NEWS_SOURCES_24H,
            "latest_published_at": row.get("latest_published_at"),
            "latest_created_at": row.get("latest_created_at"),
        },
    )


def check_event_intelligence_coverage(now: datetime) -> QualityResult:
    row = fetch_one(
        """
        SELECT COUNT(*) AS row_count,
               COUNT(DISTINCT symbol) AS symbol_count,
               MAX(processed_at) AS latest_processed_at
        FROM event_intelligence
        WHERE processed_at >= UTC_TIMESTAMP() - INTERVAL 24 HOUR
        """
    )
    row_count = int(row.get("row_count") or 0)
    symbol_count = int(row.get("symbol_count") or 0)
    active_window = official_event_window_active(now)
    ok = row_count >= MIN_EVENT_INTELLIGENCE_24H or not active_window
    return QualityResult(
        table_name="event_intelligence",
        check_name="event_intelligence_coverage_24h",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=row_count,
        failed_count=0 if ok else 1,
        summary=f"AI/rule event intelligence rows in last 24h: {row_count} across {symbol_count} symbols.",
        details={
            "min_event_intelligence_24h": MIN_EVENT_INTELLIGENCE_24H,
            "latest_processed_at": row.get("latest_processed_at"),
            "active_window": active_window,
        },
    )


def check_event_signal_features_coverage(now: datetime) -> QualityResult:
    feature_row = fetch_one(
        """
        SELECT COUNT(*) AS row_count,
               COUNT(DISTINCT symbol) AS symbol_count,
               MAX(feature_dt) AS latest_feature_dt,
               SUM(CASE WHEN confirmation_status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed_count,
               SUM(CASE WHEN confirmation_status = 'watch' THEN 1 ELSE 0 END) AS watch_count,
               SUM(CASE WHEN confirmation_status = 'risk_alert' THEN 1 ELSE 0 END) AS risk_alert_count
        FROM event_signal_features
        WHERE feature_dt >= DATE_SUB(NOW(), INTERVAL 24 HOUR)
        """
    )
    intelligence_row = fetch_one(
        """
        SELECT COUNT(*) AS row_count
        FROM event_intelligence
        WHERE processed_at >= UTC_TIMESTAMP() - INTERVAL 24 HOUR
        """
    )
    row_count = int(feature_row.get("row_count") or 0)
    symbol_count = int(feature_row.get("symbol_count") or 0)
    intelligence_count = int(intelligence_row.get("row_count") or 0)
    active_window = official_event_window_active(now)
    ok = row_count >= MIN_EVENT_SIGNAL_FEATURES_24H or intelligence_count == 0 or not active_window
    return QualityResult(
        table_name="event_signal_features",
        check_name="event_signal_features_coverage_24h",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=row_count,
        failed_count=0 if ok else 1,
        summary=(
            f"Event signal feature rows in last 24h: {row_count} across {symbol_count} symbols "
            f"from {intelligence_count} intelligence rows."
        ),
        details={
            "min_event_signal_features_24h": MIN_EVENT_SIGNAL_FEATURES_24H,
            "latest_feature_dt": feature_row.get("latest_feature_dt"),
            "confirmed_count": int(feature_row.get("confirmed_count") or 0),
            "watch_count": int(feature_row.get("watch_count") or 0),
            "risk_alert_count": int(feature_row.get("risk_alert_count") or 0),
            "active_window": active_window,
        },
    )


def check_event_strategy_candidates_recent(now: datetime) -> QualityResult:
    since = datetime.utcnow() - timedelta(hours=EVENT_STRATEGY_RUN_MAX_AGE_HOURS)
    run_row = fetch_one(
        """
        SELECT COUNT(*) AS success_count,
               MAX(started_at) AS latest_started_at
        FROM data_load_runs
        WHERE pipeline_name IN (
            'event_strategy_candidates',
            'scheduler_event_strategy_candidates_refresh'
        )
          AND status = 'success'
          AND started_at >= %(since)s
        """,
        {"since": since},
    )
    candidate_row = fetch_one(
        """
        SELECT COUNT(*) AS candidate_count,
               MAX(signal_dt) AS latest_signal_dt
        FROM signal_candidates
        WHERE strategy_group = 'events'
          AND signal_dt >= DATE_SUB(NOW(), INTERVAL 7 DAY)
        """
    )
    success_count = int(run_row.get("success_count") or 0)
    candidate_count = int(candidate_row.get("candidate_count") or 0)
    ok = success_count > 0
    return QualityResult(
        table_name="signal_candidates",
        check_name="event_strategy_candidates_recent",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=candidate_count,
        failed_count=0 if ok else 1,
        summary=(
            f"Event strategy candidate runs in last {EVENT_STRATEGY_RUN_MAX_AGE_HOURS}h: "
            f"{success_count}; current 7d candidates: {candidate_count}."
        ),
        details={
            "since": since,
            "latest_started_at": run_row.get("latest_started_at"),
            "latest_signal_dt": candidate_row.get("latest_signal_dt"),
        },
    )


def check_stock_news_coverage(now: datetime) -> QualityResult:
    active_row = fetch_one(
        """
        SELECT COUNT(*) AS active_count
        FROM stock_signals
        WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
          AND signal_active = 1
        """
    )
    news_row = fetch_one(
        """
        SELECT COUNT(*) AS stock_news_rows,
               COUNT(DISTINCT symbol) AS symbol_count,
               MAX(published_at) AS latest_published_at
        FROM stock_news
        WHERE symbol IS NOT NULL
          AND published_at >= UTC_TIMESTAMP() - INTERVAL 72 HOUR
        """
    )
    linked_row = fetch_one(
        """
        SELECT COUNT(*) AS linked_news_rows,
               COUNT(DISTINCT l.symbol) AS linked_symbol_count,
               MAX(n.published_at) AS latest_linked_published_at
        FROM event_symbol_links l
        INNER JOIN market_news_raw n ON n.id = l.event_id
        WHERE l.event_source_table = 'market_news_raw'
          AND n.published_at >= UTC_TIMESTAMP() - INTERVAL 72 HOUR
        """
    )
    active_count = int(active_row.get("active_count") or 0)
    stock_news_rows = int(news_row.get("stock_news_rows") or 0)
    symbol_count = int(news_row.get("symbol_count") or 0)
    linked_news_rows = int(linked_row.get("linked_news_rows") or 0)
    linked_symbol_count = int(linked_row.get("linked_symbol_count") or 0)
    covered_symbols = max(symbol_count, linked_symbol_count)
    total_rows = stock_news_rows + linked_news_rows
    ok = active_count == 0 or covered_symbols > 0
    return QualityResult(
        table_name="market_news_raw",
        check_name="stock_news_coverage_72h",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=total_rows,
        failed_count=0 if ok else max(active_count, 1),
        summary=(
            f"Stock-level news rows in last 72h: {total_rows} "
            f"for {covered_symbols}/{active_count} signal-active symbols."
        ),
        details={
            "active_symbol_count": active_count,
            "legacy_stock_news_rows": stock_news_rows,
            "stock_news_symbol_count": symbol_count,
            "linked_market_news_rows": linked_news_rows,
            "linked_market_news_symbol_count": linked_symbol_count,
            "latest_published_at": news_row.get("latest_published_at"),
            "latest_linked_published_at": linked_row.get("latest_linked_published_at"),
        },
    )


def check_scheduler_recent(now: datetime) -> QualityResult:
    since = datetime.utcnow() - timedelta(minutes=20)
    row = fetch_one(
        """
        SELECT COUNT(*) AS success_count,
               MAX(started_at) AS latest_started_at
        FROM data_load_runs
        WHERE pipeline_name LIKE 'scheduler_%'
          AND status = 'success'
          AND started_at >= %(since)s
        """,
        {"since": since},
    )
    success_count = int(row.get("success_count") or 0)
    ok = success_count > 0
    return QualityResult(
        table_name="data_load_runs",
        check_name="scheduler_recent_success",
        status="pass" if ok else "warn",
        severity="info" if ok else "warning",
        rows_checked=success_count,
        failed_count=0 if ok else 1,
        summary=f"Scheduler success rows in last 20 minutes: {success_count}.",
        details={"since": since, "latest_started_at": row.get("latest_started_at")},
    )


def selected_checks(scope: str) -> Iterable:
    if scope == "daily":
        return [check_calendar_window, check_daily_bhavcopy, check_delivery_fields, check_market_index_daily]
    if scope == "intraday":
        return [check_intraday_freshness, check_scheduler_recent]
    if scope == "news":
        return [
            check_news_refresh_recent,
            check_official_announcements_refresh_recent,
            check_official_announcements_coverage,
            check_event_intelligence_coverage,
            check_event_signal_features_coverage,
            check_event_strategy_candidates_recent,
            check_market_news_coverage,
            check_stock_news_coverage,
        ]
    return [
        check_calendar_window,
        check_daily_bhavcopy,
        check_delivery_fields,
        check_market_index_daily,
        check_intraday_freshness,
        check_scheduler_recent,
        check_news_refresh_recent,
        check_official_announcements_refresh_recent,
        check_official_announcements_coverage,
        check_event_intelligence_coverage,
        check_event_signal_features_coverage,
        check_event_strategy_candidates_recent,
        check_market_news_coverage,
        check_stock_news_coverage,
    ]


def run_checks(scope: str, check_dt: datetime) -> List[QualityResult]:
    results = []
    for check in selected_checks(scope):
        try:
            results.append(check(check_dt))
        except Exception as exc:
            results.append(
                QualityResult(
                    table_name="quality_runner",
                    check_name=check.__name__,
                    status="fail",
                    severity="critical",
                    summary=f"Check failed to execute: {exc}",
                    failed_count=1,
                )
            )
    return results


def main() -> int:
    args = parse_args()
    check_dt = now_ist()
    results = run_checks(args.scope, check_dt)
    records = [result.to_record(check_dt) for result in results]

    for result in results:
        log.info("%s %-8s %s", result.check_name, result.status.upper(), result.summary)

    if args.dry_run:
        log.info("DRY RUN: prepared %d quality check records.", len(records))
        return 0

    with track_data_load(
        pipeline_name="run_quality_checks",
        layer_name="base",
        source_name="internal",
        metadata={"scope": args.scope},
    ) as run:
        written = execute_many(INSERT_SQL, records)
        run.set_counts(rows_fetched=len(records), rows_inserted=written)
        log.info("Inserted %d data_quality_checks rows.", written)

    critical_failures = [r for r in results if r.status == "fail" and r.severity == "critical"]
    return 1 if critical_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
