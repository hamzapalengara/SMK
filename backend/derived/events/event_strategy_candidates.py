"""Generate normalized signal candidates from event_signal_features."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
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

from core.db import execute, fetch_all
from core.logging import get_logger
from core.run_tracking import track_data_load
from signals.models import SignalCandidate, SignalScores
from signals.persistence import upsert_signal_candidates


log = get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")

EXCLUDED_EVENT_TYPES = {
    "irrelevant",
    "routine_compliance",
    "investor_meet",
    "shareholding_disclosure",
}

BULLISH_CATALYST_TYPES = {
    "order_win",
    "acquisition",
    "corporate_action",
    "results",
    "company_update",
}

RISK_EVENT_TYPES = {
    "regulatory_action",
    "litigation",
    "management_change",
    "governance_risk",
    "company_update",
}


@dataclass
class EventFeature:
    id: int
    event_source_table: str
    event_id: int
    symbol: str
    feature_dt: datetime
    event_dt: Optional[datetime]
    event_type: Optional[str]
    sentiment: Optional[str]
    direction: Optional[str]
    source_name: Optional[str]
    source_tier: Optional[str]
    headline: Optional[str]
    source_url: Optional[str]
    materiality_score: Optional[float]
    ai_confidence_score: Optional[float]
    source_trust_score: Optional[float]
    freshness_score: Optional[float]
    price_reaction_30m: Optional[float]
    volume_ratio_30m: Optional[float]
    relative_strength_30m: Optional[float]
    delivery_confirmation_score: Optional[float]
    intraday_confirmation_score: Optional[float]
    event_signal_score: Optional[float]
    confirmation_status: Optional[str]
    risk_flags_json: Optional[str]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate event-driven signal candidates.")
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--days-back", type=int, default=5)
    parser.add_argument("--universe", choices=["n500", "all"], default="n500")
    parser.add_argument("--keep-stale", action="store_true", help="Do not clear recent event candidates first.")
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


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def pct_score(value: Optional[float]) -> float:
    if value is None:
        return 0.0
    return round(clamp(value * 100), 2)


def parse_json_list(value: Optional[str]) -> List[str]:
    if not value:
        return []
    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload if str(item).strip()]


def feature_from_row(row: Dict[str, Any]) -> EventFeature:
    return EventFeature(
        id=int(row["id"]),
        event_source_table=str(row["event_source_table"]),
        event_id=int(row["event_id"]),
        symbol=str(row["symbol"]).upper(),
        feature_dt=row["feature_dt"],
        event_dt=row.get("event_dt"),
        event_type=row.get("event_type"),
        sentiment=row.get("sentiment"),
        direction=row.get("direction"),
        source_name=row.get("source_name"),
        source_tier=row.get("source_tier"),
        headline=row.get("headline"),
        source_url=row.get("source_url"),
        materiality_score=as_float(row.get("materiality_score")),
        ai_confidence_score=as_float(row.get("ai_confidence_score")),
        source_trust_score=as_float(row.get("source_trust_score")),
        freshness_score=as_float(row.get("freshness_score")),
        price_reaction_30m=as_float(row.get("price_reaction_30m")),
        volume_ratio_30m=as_float(row.get("volume_ratio_30m")),
        relative_strength_30m=as_float(row.get("relative_strength_30m")),
        delivery_confirmation_score=as_float(row.get("delivery_confirmation_score")),
        intraday_confirmation_score=as_float(row.get("intraday_confirmation_score")),
        event_signal_score=as_float(row.get("event_signal_score")),
        confirmation_status=row.get("confirmation_status"),
        risk_flags_json=row.get("risk_flags_json"),
    )


def universe_filter_sql(universe: str) -> str:
    if universe == "all":
        return ""
    return """
      AND EXISTS (
          SELECT 1
          FROM nse_index_map im
          WHERE im.symbol = esf.symbol
      )
    """


def fetch_features(limit: int, days_back: int, universe: str) -> List[EventFeature]:
    rows = fetch_all(
        f"""
        SELECT
            esf.id,
            esf.event_source_table,
            esf.event_id,
            esf.symbol,
            esf.feature_dt,
            esf.event_dt,
            esf.event_type,
            esf.sentiment,
            esf.direction,
            esf.source_name,
            esf.source_tier,
            esf.headline,
            esf.source_url,
            esf.materiality_score,
            esf.ai_confidence_score,
            esf.source_trust_score,
            esf.freshness_score,
            esf.price_reaction_30m,
            esf.volume_ratio_30m,
            esf.relative_strength_30m,
            esf.delivery_confirmation_score,
            esf.intraday_confirmation_score,
            esf.event_signal_score,
            esf.confirmation_status,
            esf.risk_flags_json
        FROM event_signal_features esf
        WHERE esf.feature_dt >= %(since)s
          AND esf.event_signal_score >= 0.35
          {universe_filter_sql(universe)}
        ORDER BY esf.feature_dt DESC, esf.event_signal_score DESC
        LIMIT %(limit)s
        """,
        {"since": now_ist_naive() - timedelta(days=max(days_back, 1)), "limit": max(limit, 1)},
    )
    return [feature_from_row(row) for row in rows]


def strategy_signal_dt(feature: EventFeature) -> datetime:
    return feature.event_dt or feature.feature_dt


def relative_component(feature: EventFeature) -> float:
    if feature.relative_strength_30m is None:
        return 0.0
    direction = (feature.direction or "neutral").lower()
    value = feature.relative_strength_30m
    if direction == "bearish":
        value = -value
    return round(clamp(50 + value * 10), 2)


def uncertainty_for(status: str, feature: EventFeature) -> float:
    if status == "confirmed":
        return 8.0
    if status == "risk_alert":
        return 18.0 if feature.intraday_confirmation_score is None else 10.0
    if status == "event_failure":
        return 12.0
    return 30.0 if feature.intraday_confirmation_score is None else 18.0


def risk_penalty_for(strategy_name: str, feature: EventFeature) -> float:
    if strategy_name == "event_risk_alert":
        return 0.0
    penalty = 0.0
    if (feature.source_trust_score or 0) < 0.80:
        penalty += 8.0
    if feature.intraday_confirmation_score is None:
        penalty += 10.0
    if (feature.confirmation_status or "") == "awaiting_confirmation":
        penalty += 8.0
    return penalty


def base_evidence(feature: EventFeature, stage_checks: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "event_signal_feature_id": feature.id,
        "event_source_table": feature.event_source_table,
        "event_id": feature.event_id,
        "event_type": feature.event_type,
        "sentiment": feature.sentiment,
        "confirmation_status": feature.confirmation_status,
        "source_name": feature.source_name,
        "source_tier": feature.source_tier,
        "source_url": feature.source_url,
        "headline": feature.headline,
        "scores": {
            "event_signal": feature.event_signal_score,
            "materiality": feature.materiality_score,
            "source_trust": feature.source_trust_score,
            "freshness": feature.freshness_score,
            "intraday_confirmation": feature.intraday_confirmation_score,
            "delivery_confirmation": feature.delivery_confirmation_score,
        },
        "reaction": {
            "price_reaction_30m": feature.price_reaction_30m,
            "volume_ratio_30m": feature.volume_ratio_30m,
            "relative_strength_30m": feature.relative_strength_30m,
        },
        "risk_flags": parse_json_list(feature.risk_flags_json),
        "stage_checks": stage_checks,
    }


def candidate(
    feature: EventFeature,
    strategy_name: str,
    direction: str,
    signal_status: str,
    summary: str,
    why_now: str,
    failure_condition: str,
    stage_checks: List[Dict[str, Any]],
) -> SignalCandidate:
    confidence = pct_score(feature.event_signal_score)
    uncertainty = uncertainty_for(signal_status, feature)
    risk_penalty = risk_penalty_for(strategy_name, feature)
    context_adjusted = round(clamp(confidence - risk_penalty - uncertainty * 0.25), 2)
    signal_dt = strategy_signal_dt(feature)
    return SignalCandidate(
        symbol=feature.symbol,
        strategy_name=strategy_name,
        strategy_group="events",
        timeframe="event",
        signal_dt=signal_dt,
        signal_date=signal_dt.date(),
        direction=direction,
        signal_status=signal_status,
        confidence_score=confidence,
        context_adjusted_score=context_adjusted,
        scores=SignalScores(
            institutional=pct_score(feature.delivery_confirmation_score),
            technical=pct_score(feature.intraday_confirmation_score),
            relative=relative_component(feature),
            event=confidence,
            risk_penalty=risk_penalty,
            uncertainty=uncertainty,
        ),
        summary=summary[:1000],
        why_now=why_now[:1000],
        failure_condition=failure_condition[:1000],
        evidence=base_evidence(feature, stage_checks),
    )


def stage(name: str, passed: bool, detail: str) -> Dict[str, Any]:
    return {"stage": name, "passed": passed, "detail": detail}


def evaluate_feature(feature: EventFeature) -> Optional[SignalCandidate]:
    event_type = (feature.event_type or "").lower()
    status = (feature.confirmation_status or "").lower()
    direction = (feature.direction or "neutral").lower()
    sentiment = (feature.sentiment or "neutral").lower()
    event_score = feature.event_signal_score or 0.0
    materiality = feature.materiality_score or 0.0
    source_trust = feature.source_trust_score or 0.0
    stage_checks: List[Dict[str, Any]] = []

    valid_event = event_type not in EXCLUDED_EVENT_TYPES
    stage_checks.append(stage("event_type", valid_event, event_type or "missing"))
    if not valid_event:
        return None

    trusted = source_trust >= 0.70
    stage_checks.append(stage("source_trust", trusted, f"{source_trust:.3f}"))
    if not trusted:
        return None

    material = materiality >= 0.40
    stage_checks.append(stage("materiality", material, f"{materiality:.3f}"))
    if not material:
        return None

    if status == "event_failure" and event_score >= 0.50:
        stage_checks.append(stage("strategy_priority", True, "event_failure_fade"))
        fade_direction = "bearish" if direction == "bullish" else "bullish"
        return candidate(
            feature=feature,
            strategy_name="event_failure_fade",
            direction=fade_direction,
            signal_status="watch",
            summary=f"{feature.symbol}: market is rejecting the expected {direction} event reaction.",
            why_now="A material event failed to sustain the expected price reaction.",
            failure_condition="Invalidate if price reclaims the event direction with volume confirmation.",
            stage_checks=stage_checks,
        )

    is_bearish_risk = (
        direction == "bearish"
        and status in {"risk_alert", "awaiting_confirmation", "watch"}
        and event_score >= 0.55
        and (event_type in RISK_EVENT_TYPES or sentiment == "negative")
    )
    stage_checks.append(stage("risk_alert_conditions", is_bearish_risk, status))
    if is_bearish_risk:
        return candidate(
            feature=feature,
            strategy_name="event_risk_alert",
            direction="bearish",
            signal_status="risk_alert",
            summary=f"{feature.symbol}: {feature.event_type or 'event'} risk alert from {feature.source_name or 'source'}.",
            why_now="A trusted event source flagged a negative or risk-sensitive development.",
            failure_condition="Downgrade if an official clarification removes the risk or price absorbs the news with strong recovery.",
            stage_checks=stage_checks,
        )

    if direction == "bullish" and event_type in BULLISH_CATALYST_TYPES:
        confirmed = status == "confirmed" and event_score >= 0.70 and (feature.intraday_confirmation_score or 0) >= 0.55
        stage_checks.append(stage("confirmed_momentum_conditions", confirmed, status))
        if confirmed:
            return candidate(
                feature=feature,
                strategy_name="official_event_confirmed_momentum",
                direction="bullish",
                signal_status="confirmed",
                summary=f"{feature.symbol}: bullish event is confirmed by market reaction.",
                why_now="Positive event materiality is supported by intraday price/volume confirmation.",
                failure_condition="Invalidate if price loses the event reaction level or volume dries up on follow-through.",
                stage_checks=stage_checks,
            )

        watch = status in {"awaiting_confirmation", "watch"} and event_score >= 0.60
        stage_checks.append(stage("bullish_watch_conditions", watch, status))
        if watch:
            return candidate(
                feature=feature,
                strategy_name="official_event_momentum_watch",
                direction="bullish",
                signal_status="awaiting_confirmation",
                summary=f"{feature.symbol}: bullish event needs price/volume confirmation.",
                why_now="A trusted official/media event is fresh and material, but confirmation is still pending.",
                failure_condition="Drop if the first 30-60 minute reaction is weak, volume is absent, or the event is reclassified low materiality.",
                stage_checks=stage_checks,
            )

    neutral_watch = (
        direction in {"neutral", "volatile"}
        and event_type in {"results", "acquisition", "corporate_action", "litigation"}
        and event_score >= 0.60
        and materiality >= 0.55
    )
    stage_checks.append(stage("material_event_watch_conditions", neutral_watch, status))
    if neutral_watch:
        return candidate(
            feature=feature,
            strategy_name="material_event_watch",
            direction=direction,
            signal_status="awaiting_confirmation",
            summary=f"{feature.symbol}: material {feature.event_type or 'event'} requires market confirmation.",
            why_now="The event is material and fresh, but direction is not yet clear from the event classification.",
            failure_condition="Resolve to bullish/bearish only after price, volume, and delivery confirmation arrive.",
            stage_checks=stage_checks,
        )

    return None


def dedupe_candidates(candidates: Iterable[SignalCandidate]) -> List[SignalCandidate]:
    best: Dict[tuple, SignalCandidate] = {}
    for item in candidates:
        key = (item.symbol, item.strategy_name, item.signal_date, item.summary[:120])
        existing = best.get(key)
        if existing is None or item.confidence_score > existing.confidence_score:
            best[key] = item
    return sorted(best.values(), key=lambda item: (item.signal_dt, item.confidence_score), reverse=True)


def clear_recent_event_candidates(days_back: int) -> int:
    return execute(
        """
        DELETE FROM signal_candidates
        WHERE strategy_group = 'events'
          AND signal_dt >= DATE_SUB(NOW(), INTERVAL %(days_back)s DAY)
        """,
        {"days_back": max(days_back, 1)},
    )


def main() -> int:
    args = parse_args()
    if args.limit <= 0:
        raise SystemExit("--limit must be greater than zero.")

    load_env()
    with track_data_load(
        pipeline_name="event_strategy_candidates",
        layer_name="derived",
        source_name="event_signal_features",
        timeframe="event",
        metadata={
            "limit": args.limit,
            "days_back": args.days_back,
            "universe": args.universe,
            "keep_stale": args.keep_stale,
            "dry_run": args.dry_run,
        },
    ) as run:
        features = fetch_features(args.limit, args.days_back, args.universe)
        candidates = dedupe_candidates(candidate for feature in features if (candidate := evaluate_feature(feature)))

        if args.dry_run:
            written = 0
            cleared = 0
            log.info("DRY RUN: prepared %d event signal candidates from %d features.", len(candidates), len(features))
            for item in candidates[:20]:
                log.info(
                    "%s %-35s %-22s score=%.2f",
                    item.symbol,
                    item.strategy_name,
                    item.signal_status,
                    item.confidence_score,
                )
        else:
            cleared = 0 if args.keep_stale else clear_recent_event_candidates(args.days_back)
            written = upsert_signal_candidates(candidates)
            log.info(
                "Cleared %d stale event candidates; upserted %d current candidates from %d features.",
                cleared,
                written,
                len(features),
            )

        run.set_counts(rows_fetched=len(features), rows_inserted=written, rows_updated=cleared)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
