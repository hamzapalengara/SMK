"""Build derived event confirmation features from raw events and market data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo
import argparse
import json
import sys

from dotenv import load_dotenv


for parent in Path(__file__).resolve().parents:
    if (parent / "core").exists():
        sys.path.insert(0, str(parent))
        BACKEND_ROOT = parent
        break
else:
    BACKEND_ROOT = Path(__file__).resolve().parents[2]

from core.db import execute_many, fetch_all
from core.logging import get_logger
from core.run_tracking import track_data_load


log = get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = time(9, 20)
MARKET_CLOSE = time(15, 30)
SESSION_MINUTES = 375

INSERT_SQL = """
INSERT INTO event_signal_features (
    event_source_table, event_id, symbol, feature_dt, feature_date,
    event_dt, event_date, event_type, sentiment, direction,
    source_name, source_tier, headline, source_url,
    materiality_score, ai_confidence_score, source_trust_score, freshness_score,
    price_reaction_15m, price_reaction_30m, price_reaction_60m,
    volume_ratio_30m, relative_strength_30m,
    delivery_confirmation_score, intraday_confirmation_score,
    event_signal_score, confirmation_status, risk_flags_json, evidence_json
) VALUES (
    %(event_source_table)s, %(event_id)s, %(symbol)s, %(feature_dt)s, %(feature_date)s,
    %(event_dt)s, %(event_date)s, %(event_type)s, %(sentiment)s, %(direction)s,
    %(source_name)s, %(source_tier)s, %(headline)s, %(source_url)s,
    %(materiality_score)s, %(ai_confidence_score)s, %(source_trust_score)s, %(freshness_score)s,
    %(price_reaction_15m)s, %(price_reaction_30m)s, %(price_reaction_60m)s,
    %(volume_ratio_30m)s, %(relative_strength_30m)s,
    %(delivery_confirmation_score)s, %(intraday_confirmation_score)s,
    %(event_signal_score)s, %(confirmation_status)s, %(risk_flags_json)s, %(evidence_json)s
)
ON DUPLICATE KEY UPDATE
    feature_dt = VALUES(feature_dt),
    feature_date = VALUES(feature_date),
    event_dt = VALUES(event_dt),
    event_date = VALUES(event_date),
    event_type = VALUES(event_type),
    sentiment = VALUES(sentiment),
    direction = VALUES(direction),
    source_name = VALUES(source_name),
    source_tier = VALUES(source_tier),
    headline = VALUES(headline),
    source_url = VALUES(source_url),
    materiality_score = VALUES(materiality_score),
    ai_confidence_score = VALUES(ai_confidence_score),
    source_trust_score = VALUES(source_trust_score),
    freshness_score = VALUES(freshness_score),
    price_reaction_15m = VALUES(price_reaction_15m),
    price_reaction_30m = VALUES(price_reaction_30m),
    price_reaction_60m = VALUES(price_reaction_60m),
    volume_ratio_30m = VALUES(volume_ratio_30m),
    relative_strength_30m = VALUES(relative_strength_30m),
    delivery_confirmation_score = VALUES(delivery_confirmation_score),
    intraday_confirmation_score = VALUES(intraday_confirmation_score),
    event_signal_score = VALUES(event_signal_score),
    confirmation_status = VALUES(confirmation_status),
    risk_flags_json = VALUES(risk_flags_json),
    evidence_json = VALUES(evidence_json),
    updated_at = CURRENT_TIMESTAMP
"""


@dataclass
class EventItem:
    event_source_table: str
    event_id: int
    symbol: str
    event_dt: Optional[datetime]
    source_name: Optional[str]
    source_tier: Optional[str]
    headline: Optional[str]
    source_url: Optional[str]
    event_type: Optional[str]
    sentiment: Optional[str]
    materiality_score: Optional[float]
    confidence_score: Optional[float]
    time_horizon: Optional[str]
    risk_flags_json: Optional[str]
    summary_short: Optional[str]
    processed_at: Optional[datetime]
    model_name: Optional[str]
    model_version: Optional[str]
    link_confidence: Optional[float]
    is_primary_link: Optional[int]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build event_signal_features from event intelligence.")
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--days-back", type=int, default=5)
    parser.add_argument("--symbol", default=None)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def load_env() -> None:
    load_dotenv(BACKEND_ROOT / ".env")
    for parent in BACKEND_ROOT.parents:
        env_path = parent / ".env"
        if env_path.exists():
            load_dotenv(env_path)


def now_ist_naive() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def as_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clamp(value: Optional[float], low: float = 0.0, high: float = 1.0) -> Optional[float]:
    if value is None:
        return None
    return max(low, min(high, value))


def score(value: Optional[float], digits: int = 3) -> Optional[float]:
    if value is None:
        return None
    return round(max(0.0, min(1.0, value)), digits)


def pct(value: Optional[float], digits: int = 4) -> Optional[float]:
    if value is None:
        return None
    return round(value, digits)


def safe_div(numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def json_default(value: Any) -> str:
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    return str(value)


def parse_json_list(value: Optional[str]) -> List[str]:
    if not value:
        return []
    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [str(item)[:100] for item in payload if str(item).strip()]


def fetch_one(sql: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rows = fetch_all(sql, params)
    return rows[0] if rows else {}


def build_events_sql(symbol: Optional[str]) -> str:
    symbol_filter = "AND ei.symbol = %(symbol)s" if symbol else ""
    return f"""
    SELECT *
    FROM (
        SELECT
            ei.event_source_table,
            ei.event_id,
            ei.symbol,
            c.announcement_dt AS event_dt,
            c.source AS source_name,
            'T0' AS source_tier,
            COALESCE(ei.summary_short, c.headline) AS headline,
            COALESCE(c.url, c.attachment_url) AS source_url,
            ei.event_type,
            ei.sentiment,
            ei.materiality_score,
            ei.confidence_score,
            ei.time_horizon,
            ei.risk_flags_json,
            ei.summary_short,
            ei.processed_at,
            ei.model_name,
            ei.model_version,
            1.0 AS link_confidence,
            1 AS is_primary_link
        FROM event_intelligence ei
        INNER JOIN corporate_announcements_raw c
            ON ei.event_source_table = 'corporate_announcements_raw'
           AND ei.event_id = c.id
        LEFT JOIN event_intelligence newer
            ON newer.event_source_table = ei.event_source_table
           AND newer.event_id = ei.event_id
           AND newer.symbol <=> ei.symbol
           AND (
                COALESCE(newer.processed_at, '1970-01-01') > COALESCE(ei.processed_at, '1970-01-01')
                OR (newer.processed_at <=> ei.processed_at AND newer.id > ei.id)
           )
        WHERE newer.id IS NULL
          AND ei.symbol IS NOT NULL
          AND c.announcement_dt >= %(since)s
          {symbol_filter}

        UNION ALL

        SELECT
            ei.event_source_table,
            ei.event_id,
            ei.symbol,
            n.published_at AS event_dt,
            COALESCE(n.publisher, n.source) AS source_name,
            n.source_tier,
            COALESCE(ei.summary_short, n.headline) AS headline,
            n.url AS source_url,
            ei.event_type,
            ei.sentiment,
            ei.materiality_score,
            ei.confidence_score,
            ei.time_horizon,
            ei.risk_flags_json,
            ei.summary_short,
            ei.processed_at,
            ei.model_name,
            ei.model_version,
            l.confidence AS link_confidence,
            l.is_primary AS is_primary_link
        FROM event_intelligence ei
        INNER JOIN market_news_raw n
            ON ei.event_source_table = 'market_news_raw'
           AND ei.event_id = n.id
        LEFT JOIN event_symbol_links l
            ON l.event_source_table = 'market_news_raw'
           AND l.event_id = n.id
           AND l.symbol = ei.symbol
        LEFT JOIN event_intelligence newer
            ON newer.event_source_table = ei.event_source_table
           AND newer.event_id = ei.event_id
           AND newer.symbol <=> ei.symbol
           AND (
                COALESCE(newer.processed_at, '1970-01-01') > COALESCE(ei.processed_at, '1970-01-01')
                OR (newer.processed_at <=> ei.processed_at AND newer.id > ei.id)
           )
        WHERE newer.id IS NULL
          AND ei.symbol IS NOT NULL
          AND n.published_at >= %(since)s
          {symbol_filter}
    ) events
    ORDER BY event_dt DESC, processed_at DESC
    LIMIT %(limit)s
    """


def event_from_row(row: Dict[str, Any]) -> EventItem:
    return EventItem(
        event_source_table=str(row["event_source_table"]),
        event_id=int(row["event_id"]),
        symbol=str(row["symbol"]).strip().upper(),
        event_dt=row.get("event_dt"),
        source_name=row.get("source_name"),
        source_tier=row.get("source_tier"),
        headline=row.get("headline"),
        source_url=row.get("source_url"),
        event_type=row.get("event_type"),
        sentiment=row.get("sentiment"),
        materiality_score=as_float(row.get("materiality_score")),
        confidence_score=as_float(row.get("confidence_score")),
        time_horizon=row.get("time_horizon"),
        risk_flags_json=row.get("risk_flags_json"),
        summary_short=row.get("summary_short"),
        processed_at=row.get("processed_at"),
        model_name=row.get("model_name"),
        model_version=row.get("model_version"),
        link_confidence=as_float(row.get("link_confidence")),
        is_primary_link=as_int(row.get("is_primary_link")),
    )


def fetch_events(limit: int, days_back: int, symbol: Optional[str]) -> List[EventItem]:
    since = now_ist_naive() - timedelta(days=max(days_back, 1))
    params: Dict[str, Any] = {"since": since, "limit": max(limit, 1)}
    if symbol:
        params["symbol"] = symbol.strip().upper()
    rows = fetch_all(build_events_sql(symbol), params)
    events = []
    seen = set()
    for row in rows:
        event = event_from_row(row)
        # Deduplicate same-day similar events to prevent feed spam
        event_date = event.event_dt.date() if event.event_dt else None
        key = (event.symbol, event_date, event.event_type)
        if key not in seen:
            seen.add(key)
            events.append(event)
    return events


def source_trust_score(item: EventItem) -> float:
    if item.event_source_table == "corporate_announcements_raw":
        return 1.0
    tier_scores = {"T0": 1.0, "T1": 0.85, "T2": 0.70, "T3": 0.50}
    base = tier_scores.get((item.source_tier or "").upper(), 0.45)
    link = clamp(item.link_confidence, 0.0, 1.0)
    if link is None:
        link = 0.55
    primary_bonus = 0.05 if item.is_primary_link else -0.08
    return round(max(0.15, min(1.0, base * (0.75 + 0.25 * link) + primary_bonus)), 3)


def freshness_score(item: EventItem, feature_dt: datetime) -> float:
    event_dt = item.event_dt or item.processed_at
    if not event_dt:
        return 0.35
    age_hours = max((feature_dt - event_dt).total_seconds() / 3600, 0)
    if age_hours <= 1:
        return 1.0
    if age_hours <= 4:
        return 0.85
    if age_hours <= 24:
        return 0.65
    if age_hours <= 72:
        return 0.40
    return 0.20


def direction_for(item: EventItem, risk_flags: List[str]) -> str:
    event_type = (item.event_type or "").lower()
    sentiment = (item.sentiment or "").lower()
    risk_text = " ".join(risk_flags).lower()

    if event_type in {"regulatory_action", "litigation", "governance_risk"}:
        return "bearish"
    if any(word in risk_text for word in ("fraud", "probe", "default", "insolvency", "governance")):
        return "bearish"
    if sentiment == "positive":
        return "bullish"
    if sentiment == "negative":
        return "bearish"
    if sentiment == "mixed":
        return "volatile"
    return "neutral"


def average(values: Iterable[Optional[float]]) -> Optional[float]:
    cleaned = [value for value in values if value is not None]
    if not cleaned:
        return None
    return sum(cleaned) / len(cleaned)


def fetch_daily_profile(symbol: str, event_dt: Optional[datetime]) -> Dict[str, Any]:
    rows = fetch_all(
        """
        SELECT trade_date, close_price, ttl_trd_qty, deliv_qty, deliv_per
        FROM nse_bhav_data
        WHERE symbol = %(symbol)s
          AND series = 'EQ'
        ORDER BY trade_date DESC
        LIMIT 20
        """,
        {"symbol": symbol},
    )
    if not rows:
        return {
            "latest_trade_date": None,
            "avg_volume_20d": None,
            "delivery_confirmation_score": None,
            "delivery_basis": "no_daily_rows",
        }

    latest = rows[0]
    previous = rows[1:]
    avg_volume_20d = average(as_float(row.get("ttl_trd_qty")) for row in rows)
    prev_avg_deliv_qty = average(as_float(row.get("deliv_qty")) for row in previous[:10])
    prev_avg_deliv_per = average(as_float(row.get("deliv_per")) for row in previous[:10])
    latest_deliv_qty = as_float(latest.get("deliv_qty"))
    latest_deliv_per = as_float(latest.get("deliv_per"))
    latest_trade_date = latest.get("trade_date")
    event_date = event_dt.date() if event_dt else None

    delivery_score = None
    delivery_basis = "not_post_event"
    after_market_event = bool(event_dt and event_dt.time() > MARKET_CLOSE)
    has_post_event_delivery = False
    if latest_trade_date and event_date:
        has_post_event_delivery = latest_trade_date > event_date if after_market_event else latest_trade_date >= event_date

    if has_post_event_delivery:
        qty_ratio = safe_div(latest_deliv_qty, prev_avg_deliv_qty)
        per_ratio = safe_div(latest_deliv_per, prev_avg_deliv_per)
        qty_score = score((qty_ratio - 0.85) / 1.15 if qty_ratio is not None else None)
        per_score = score((per_ratio - 0.90) / 0.80 if per_ratio is not None else None)
        parts = [part for part in (qty_score, per_score) if part is not None]
        if parts:
            delivery_score = round(sum(parts) / len(parts), 3)
            delivery_basis = "post_event_delivery"
    elif latest_deliv_qty is not None and prev_avg_deliv_qty:
        context_ratio = safe_div(latest_deliv_qty, prev_avg_deliv_qty)
        if context_ratio and context_ratio >= 1.35:
            delivery_basis = "pre_event_accumulation_context"

    return {
        "latest_trade_date": latest_trade_date,
        "latest_close": as_float(latest.get("close_price")),
        "latest_delivery_qty": latest_deliv_qty,
        "latest_delivery_per": latest_deliv_per,
        "avg_volume_20d": avg_volume_20d,
        "prev_avg_deliv_qty_10d": prev_avg_deliv_qty,
        "prev_avg_deliv_per_10d": prev_avg_deliv_per,
        "delivery_confirmation_score": delivery_score,
        "delivery_basis": delivery_basis,
    }


def anchor_start_for(event_dt: datetime) -> datetime:
    if event_dt.time() < MARKET_OPEN:
        return datetime.combine(event_dt.date(), MARKET_OPEN)
    return event_dt


def fetch_anchor_bar(symbol: str, event_dt: datetime) -> Dict[str, Any]:
    anchor_from = anchor_start_for(event_dt)
    return fetch_one(
        """
        SELECT dt, close
        FROM intraday_ohlcv
        WHERE symbol = %(symbol)s
          AND tf = '5m'
          AND dt >= %(anchor_from)s
          AND dt <= DATE_ADD(%(anchor_from)s, INTERVAL 5 DAY)
        ORDER BY dt ASC
        LIMIT 1
        """,
        {"symbol": symbol, "anchor_from": anchor_from},
    )


def fetch_bar_after(symbol: str, anchor_dt: datetime, minutes: int) -> Dict[str, Any]:
    return fetch_one(
        """
        SELECT dt, close
        FROM intraday_ohlcv
        WHERE symbol = %(symbol)s
          AND tf = '5m'
          AND dt >= DATE_ADD(%(anchor_dt)s, INTERVAL %(minutes)s MINUTE)
          AND dt <= DATE_ADD(%(anchor_dt)s, INTERVAL %(max_minutes)s MINUTE)
        ORDER BY dt ASC
        LIMIT 1
        """,
        {"symbol": symbol, "anchor_dt": anchor_dt, "minutes": minutes, "max_minutes": minutes + 20},
    )


def fetch_volume_window(symbol: str, anchor_dt: datetime) -> Dict[str, Any]:
    return fetch_one(
        """
        SELECT
            SUM(CASE
                WHEN dt >= %(anchor_dt)s
                 AND dt < DATE_ADD(%(anchor_dt)s, INTERVAL 30 MINUTE)
                THEN COALESCE(volume, 0) ELSE 0 END
            ) AS after_volume,
            COUNT(CASE
                WHEN dt >= %(anchor_dt)s
                 AND dt < DATE_ADD(%(anchor_dt)s, INTERVAL 30 MINUTE)
                THEN 1 END
            ) AS after_bars,
            SUM(CASE
                WHEN dt >= DATE_SUB(%(anchor_dt)s, INTERVAL 30 MINUTE)
                 AND dt < %(anchor_dt)s
                THEN COALESCE(volume, 0) ELSE 0 END
            ) AS before_volume,
            COUNT(CASE
                WHEN dt >= DATE_SUB(%(anchor_dt)s, INTERVAL 30 MINUTE)
                 AND dt < %(anchor_dt)s
                THEN 1 END
            ) AS before_bars
        FROM intraday_ohlcv
        WHERE symbol = %(symbol)s
          AND tf = '5m'
          AND dt >= DATE_SUB(%(anchor_dt)s, INTERVAL 30 MINUTE)
          AND dt < DATE_ADD(%(anchor_dt)s, INTERVAL 30 MINUTE)
        """,
        {"symbol": symbol, "anchor_dt": anchor_dt},
    )


def price_reaction(anchor_close: Optional[float], later_close: Optional[float]) -> Optional[float]:
    if anchor_close is None or later_close is None or anchor_close == 0:
        return None
    return (later_close - anchor_close) / anchor_close * 100


def fetch_index_reaction(anchor_dt: datetime, minutes: int) -> Optional[float]:
    start = fetch_one(
        """
        SELECT dt, close_price
        FROM market_index_ohlcv
        WHERE index_symbol = 'NIFTY_50'
          AND timeframe = '5m'
          AND dt >= %(anchor_dt)s
          AND dt <= DATE_ADD(%(anchor_dt)s, INTERVAL 20 MINUTE)
        ORDER BY dt ASC
        LIMIT 1
        """,
        {"anchor_dt": anchor_dt},
    )
    if not start:
        return None
    later = fetch_one(
        """
        SELECT dt, close_price
        FROM market_index_ohlcv
        WHERE index_symbol = 'NIFTY_50'
          AND timeframe = '5m'
          AND dt >= DATE_ADD(%(anchor_dt)s, INTERVAL %(minutes)s MINUTE)
          AND dt <= DATE_ADD(%(anchor_dt)s, INTERVAL %(max_minutes)s MINUTE)
        ORDER BY dt ASC
        LIMIT 1
        """,
        {"anchor_dt": anchor_dt, "minutes": minutes, "max_minutes": minutes + 20},
    )
    return price_reaction(as_float(start.get("close_price")), as_float(later.get("close_price")))


def reaction_score(direction: str, reaction: Optional[float]) -> Optional[float]:
    if reaction is None:
        return None
    if direction == "bullish":
        return score((reaction + 0.25) / 1.75)
    if direction == "bearish":
        return score((-reaction + 0.25) / 1.75)
    if direction == "volatile":
        return score(abs(reaction) / 1.50)
    return score(abs(reaction) / 1.20)


def volume_score(volume_ratio: Optional[float]) -> Optional[float]:
    if volume_ratio is None:
        return None
    return score((volume_ratio - 0.80) / 2.20)


def combine_scores(weighted_scores: Iterable[tuple[Optional[float], float]]) -> Optional[float]:
    total_weight = 0.0
    total_score = 0.0
    for value, weight in weighted_scores:
        if value is None:
            continue
        total_weight += weight
        total_score += value * weight
    if total_weight == 0:
        return None
    return score(total_score / total_weight)


def cap_unconfirmed_score(event_score: Optional[float], direction: str, intraday_score: Optional[float],
                          delivery_score: Optional[float]) -> Optional[float]:
    if event_score is None:
        return None
    if intraday_score is None and delivery_score is None:
        return round(min(event_score, 0.75 if direction == "bearish" else 0.68), 3)
    if intraday_score is None:
        return round(min(event_score, 0.78), 3)
    return event_score


def score_intraday(direction: str, reaction_15m: Optional[float], reaction_30m: Optional[float],
                   reaction_60m: Optional[float], volume_ratio: Optional[float]) -> Optional[float]:
    main_reaction = reaction_30m
    if main_reaction is None:
        main_reaction = reaction_15m if reaction_15m is not None else reaction_60m
    price_score = reaction_score(direction, main_reaction)
    vol_score = volume_score(volume_ratio)
    if price_score is None:
        return None
    if vol_score is None:
        return price_score
    return combine_scores([(price_score, 0.70), (vol_score, 0.30)])


def fetch_intraday_features(symbol: str, event_dt: Optional[datetime], direction: str,
                            daily_profile: Dict[str, Any]) -> Dict[str, Any]:
    if event_dt is None:
        return {"basis": "no_event_dt"}

    anchor = fetch_anchor_bar(symbol, event_dt)
    if not anchor:
        return {"basis": "awaiting_intraday_bar", "anchor_from": anchor_start_for(event_dt)}

    anchor_dt = anchor.get("dt")
    anchor_close = as_float(anchor.get("close"))
    reactions: Dict[str, Optional[float]] = {}
    later_bars: Dict[str, Any] = {}
    for minutes in (15, 30, 60):
        later = fetch_bar_after(symbol, anchor_dt, minutes)
        later_bars[f"{minutes}m"] = {
            "dt": later.get("dt"),
            "close": as_float(later.get("close")),
        } if later else None
        reactions[f"{minutes}m"] = price_reaction(anchor_close, as_float(later.get("close")) if later else None)

    volume = fetch_volume_window(symbol, anchor_dt)
    after_volume = as_float(volume.get("after_volume"))
    before_volume = as_float(volume.get("before_volume"))
    before_bars = as_int(volume.get("before_bars")) or 0
    volume_basis = "previous_30m"
    volume_ratio = safe_div(after_volume, before_volume) if before_bars >= 2 else None
    if volume_ratio is None:
        avg_volume_20d = daily_profile.get("avg_volume_20d")
        expected_30m_volume = avg_volume_20d * 30 / SESSION_MINUTES if avg_volume_20d else None
        volume_ratio = safe_div(after_volume, expected_30m_volume)
        volume_basis = "20d_daily_volume_scaled"

    index_reaction_30m = fetch_index_reaction(anchor_dt, 30)
    relative_strength_30m = None
    if reactions["30m"] is not None and index_reaction_30m is not None:
        relative_strength_30m = reactions["30m"] - index_reaction_30m

    intraday_score = score_intraday(
        direction=direction,
        reaction_15m=reactions["15m"],
        reaction_30m=reactions["30m"],
        reaction_60m=reactions["60m"],
        volume_ratio=volume_ratio,
    )

    return {
        "basis": "intraday_5m",
        "anchor_dt": anchor_dt,
        "anchor_close": anchor_close,
        "later_bars": later_bars,
        "price_reaction_15m": pct(reactions["15m"]),
        "price_reaction_30m": pct(reactions["30m"]),
        "price_reaction_60m": pct(reactions["60m"]),
        "volume_ratio_30m": pct(volume_ratio),
        "volume_basis": volume_basis,
        "after_volume_30m": after_volume,
        "before_volume_30m": before_volume,
        "after_bars_30m": as_int(volume.get("after_bars")),
        "before_bars_30m": before_bars,
        "index_reaction_30m": pct(index_reaction_30m),
        "relative_strength_30m": pct(relative_strength_30m),
        "intraday_confirmation_score": intraday_score,
    }


def event_failure(direction: str, reaction_30m: Optional[float], materiality: float) -> bool:
    if reaction_30m is None or materiality < 0.45:
        return False
    if direction == "bullish" and reaction_30m <= -0.40:
        return True
    if direction == "bearish" and reaction_30m >= 0.40:
        return True
    return False


def confirmation_status(item: EventItem, direction: str, event_score: Optional[float],
                        intraday_score: Optional[float], reaction_30m: Optional[float]) -> str:
    materiality = item.materiality_score if item.materiality_score is not None else 0.30
    event_type = (item.event_type or "").lower()
    if event_type == "irrelevant" or materiality < 0.20:
        return "ignore"
    if event_failure(direction, reaction_30m, materiality):
        return "event_failure"
    if direction == "bearish" and event_score is not None and event_score >= 0.55:
        if intraday_score is None or intraday_score >= 0.40:
            return "risk_alert"
    if intraday_score is None:
        if event_score is not None and event_score >= 0.65:
            return "awaiting_confirmation"
        if event_score is not None and event_score >= 0.45:
            return "watch"
        return "context"
    if event_score is not None and event_score >= 0.70 and intraday_score >= 0.55:
        return "confirmed"
    if event_score is not None and event_score >= 0.50:
        return "watch"
    return "context"


def build_record(item: EventItem, feature_dt: datetime) -> Dict[str, Any]:
    risk_flags = parse_json_list(item.risk_flags_json)
    direction = direction_for(item, risk_flags)
    materiality = score(item.materiality_score if item.materiality_score is not None else 0.30)
    ai_confidence = score(item.confidence_score if item.confidence_score is not None else 0.55)
    trust = score(source_trust_score(item))
    freshness = score(freshness_score(item, feature_dt))
    daily_profile = fetch_daily_profile(item.symbol, item.event_dt)
    intraday = fetch_intraday_features(item.symbol, item.event_dt, direction, daily_profile)
    delivery_score = daily_profile.get("delivery_confirmation_score")
    intraday_score = intraday.get("intraday_confirmation_score")

    event_score = combine_scores(
        [
            (materiality, 0.30),
            (ai_confidence, 0.10),
            (trust, 0.20),
            (freshness, 0.15),
            (intraday_score, 0.20),
            (delivery_score, 0.05),
        ]
    )
    event_score = cap_unconfirmed_score(event_score, direction, intraday_score, delivery_score)
    status = confirmation_status(
        item=item,
        direction=direction,
        event_score=event_score,
        intraday_score=intraday_score,
        reaction_30m=intraday.get("price_reaction_30m"),
    )

    evidence = {
        "time_horizon": item.time_horizon,
        "model": {"name": item.model_name, "version": item.model_version, "processed_at": item.processed_at},
        "component_scores": {
            "materiality": materiality,
            "ai_confidence": ai_confidence,
            "source_trust": trust,
            "freshness": freshness,
            "intraday_confirmation": intraday_score,
            "delivery_confirmation": delivery_score,
        },
        "source": {
            "source_table": item.event_source_table,
            "source_name": item.source_name,
            "source_tier": item.source_tier,
            "link_confidence": item.link_confidence,
            "is_primary_link": item.is_primary_link,
        },
        "daily_profile": daily_profile,
        "intraday": intraday,
    }

    return {
        "event_source_table": item.event_source_table,
        "event_id": item.event_id,
        "symbol": item.symbol,
        "feature_dt": feature_dt,
        "feature_date": feature_dt.date(),
        "event_dt": item.event_dt,
        "event_date": item.event_dt.date() if item.event_dt else None,
        "event_type": item.event_type,
        "sentiment": item.sentiment,
        "direction": direction,
        "source_name": item.source_name,
        "source_tier": item.source_tier,
        "headline": item.headline,
        "source_url": item.source_url,
        "materiality_score": materiality,
        "ai_confidence_score": ai_confidence,
        "source_trust_score": trust,
        "freshness_score": freshness,
        "price_reaction_15m": intraday.get("price_reaction_15m"),
        "price_reaction_30m": intraday.get("price_reaction_30m"),
        "price_reaction_60m": intraday.get("price_reaction_60m"),
        "volume_ratio_30m": intraday.get("volume_ratio_30m"),
        "relative_strength_30m": intraday.get("relative_strength_30m"),
        "delivery_confirmation_score": delivery_score,
        "intraday_confirmation_score": intraday_score,
        "event_signal_score": event_score,
        "confirmation_status": status,
        "risk_flags_json": json.dumps(risk_flags, ensure_ascii=False),
        "evidence_json": json.dumps(evidence, default=json_default, ensure_ascii=False),
    }


def build_records(items: Iterable[EventItem], feature_dt: datetime) -> List[Dict[str, Any]]:
    records = []
    for item in items:
        try:
            records.append(build_record(item, feature_dt))
        except Exception as exc:
            log.warning("Skipping %s:%s:%s due to feature error: %s",
                        item.event_source_table, item.event_id, item.symbol, exc)
    return records


def main() -> int:
    args = parse_args()
    if args.limit <= 0:
        raise SystemExit("--limit must be greater than zero.")

    load_env()
    feature_dt = now_ist_naive()

    with track_data_load(
        pipeline_name="event_signal_features",
        layer_name="derived",
        source_name="event_intelligence",
        timeframe="event",
        metadata={
            "limit": args.limit,
            "days_back": args.days_back,
            "symbol": args.symbol,
            "dry_run": args.dry_run,
        },
    ) as run:
        items = fetch_events(args.limit, args.days_back, args.symbol)
        records = build_records(items, feature_dt)

        if args.dry_run:
            written = 0
            log.info("DRY RUN: prepared %d event_signal_features rows from %d events.", len(records), len(items))
            for record in records[:10]:
                log.info(
                    "%s %-12s %-22s score=%s status=%s",
                    record["symbol"],
                    record["direction"],
                    record["event_type"] or "-",
                    record["event_signal_score"],
                    record["confirmation_status"],
                )
        else:
            written = execute_many(INSERT_SQL, records, batch_size=100)
            log.info("Upserted %d event_signal_features rows.", written)

        run.set_counts(rows_fetched=len(items), rows_inserted=written)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
