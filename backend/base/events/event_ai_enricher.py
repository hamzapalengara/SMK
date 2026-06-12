"""Enrich raw official/media events with type, sentiment, and materiality."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
import argparse
import json
import os
import re
import sys
import time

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

DEFAULT_MODEL = "gemini-2.5-flash"
MODEL_VERSION = "event_enrichment_v5"

INSERT_SQL = """
INSERT INTO event_intelligence (
    event_source_table, event_id, symbol, event_type, sentiment,
    materiality_score, confidence_score, time_horizon, risk_flags_json,
    affected_drivers_json, summary_short, summary_detailed,
    model_name, model_version, processed_at
) VALUES (
    %(event_source_table)s, %(event_id)s, %(symbol)s, %(event_type)s, %(sentiment)s,
    %(materiality_score)s, %(confidence_score)s, %(time_horizon)s, %(risk_flags_json)s,
    %(affected_drivers_json)s, %(summary_short)s, %(summary_detailed)s,
    %(model_name)s, %(model_version)s, %(processed_at)s
)
ON DUPLICATE KEY UPDATE
    event_type = VALUES(event_type),
    sentiment = VALUES(sentiment),
    materiality_score = VALUES(materiality_score),
    confidence_score = VALUES(confidence_score),
    time_horizon = VALUES(time_horizon),
    risk_flags_json = VALUES(risk_flags_json),
    affected_drivers_json = VALUES(affected_drivers_json),
    summary_short = VALUES(summary_short),
    summary_detailed = VALUES(summary_detailed),
    processed_at = VALUES(processed_at)
"""

OFFICIAL_PENDING_SQL = """
SELECT
    'corporate_announcements_raw' AS event_source_table,
    c.id AS event_id,
    c.symbol,
    c.source,
    'T0' AS source_tier,
    c.category,
    c.headline,
    c.body,
    c.url,
    c.attachment_url,
    c.extracted_text,
    c.announcement_dt AS event_dt,
    NULL AS publisher,
    'exchange_symbol' AS match_method,
    1.0 AS link_confidence,
    1 AS is_primary
FROM corporate_announcements_raw c
LEFT JOIN event_intelligence ei
    ON ei.event_source_table = 'corporate_announcements_raw'
   AND ei.event_id = c.id
   AND ei.symbol <=> c.symbol
   AND ei.model_name = %(model_name)s
   AND ei.model_version = %(model_version)s
WHERE c.announcement_dt >= %(since)s
  AND ei.id IS NULL
ORDER BY c.announcement_dt DESC
LIMIT %(limit)s
"""

MEDIA_PENDING_SQL = """
SELECT
    'market_news_raw' AS event_source_table,
    n.id AS event_id,
    l.symbol,
    n.source,
    n.source_tier,
    NULL AS category,
    n.headline,
    n.body,
    n.url,
    NULL AS attachment_url,
    NULL AS extracted_text,
    n.published_at AS event_dt,
    n.publisher,
    l.match_method,
    l.confidence AS link_confidence,
    l.is_primary
FROM event_symbol_links l
INNER JOIN market_news_raw n ON n.id = l.event_id
LEFT JOIN event_intelligence ei
    ON ei.event_source_table = 'market_news_raw'
   AND ei.event_id = n.id
   AND ei.symbol = l.symbol
   AND ei.model_name = %(model_name)s
   AND ei.model_version = %(model_version)s
WHERE l.event_source_table = 'market_news_raw'
  AND n.published_at >= %(since)s
  AND ei.id IS NULL
ORDER BY n.published_at DESC, l.is_primary DESC, l.confidence DESC
LIMIT %(limit)s
"""

NEGATIVE_WORDS = (
    "fraud",
    "probe",
    "insolvency",
    "default",
    "downgrade",
    "resignation",
    "penalty",
    "non-compliance",
    "falls",
    "decline",
    "bearish",
    "cuts",
    "loss",
    "lower",
    "show cause",
    "violation",
    "investigation",
    "non-approval",
)

POSITIVE_WORDS = (
    "purchase order",
    "work order",
    "order win",
    "order received",
    "contract",
    "acquisition",
    "surges",
    "upside",
    "buy",
    "upgrade",
    "dividend",
    "bonus",
    "record date",
    "partnership",
    "joint venture",
    "approval",
)

ROUTINE_WORDS = (
    "trading window closure",
    "closure of trading window",
    "newspaper advertisement",
    "newspaper publication",
    "compliance certificate",
    "certificate under regulation",
    "secretarial compliance",
    "scrutinizer",
    "voting results",
    "postal ballot",
    "loss of share certificate",
    "duplicate share certificate",
    "machine readable financial results",
    "exchange had sought clarification",
    "sought clarification",
    "board meeting intimation",
    "meeting of board of directors",
    "communication to shareholders",
    "tax exemption",
    "lower tax deduction",
    "tax deduction at source",
    "tds",
    "non-executive director",
    "independent director",
    "regulation 47",
    "regulation 74",
)

EVENT_KEYWORDS = (
    ("routine_compliance", ROUTINE_WORDS),
    ("investor_meet", ("earnings call transcript", "conference call", "investor presentation", "audio recording")),
    ("litigation", ("court", "tribunal", "appeal", "judgement", "judgment", "hon'ble", "honble")),
    ("regulatory_action", (
        "penalty",
        "non-compliance",
        "fine",
        "probe",
        "show cause",
        "sebi order",
        "rbi action",
        "adjudication",
        "inspection",
        "investigation",
        "violation",
    )),
    ("corporate_action", ("dividend", "bonus", "split", "record date", "ex-dividend")),
    ("order_win", (
        "purchase order",
        "work order",
        "order win",
        "order received",
        "letter of award",
        "letter of intent",
        "loa",
        "contract",
    )),
    ("acquisition", ("acquisition", "acquire", "joint venture", "stake")),
    ("management_change", ("resignation", "appointed", "appointment", "ceo", "cfo", "director")),
    ("shareholding_disclosure", ("regulation 10(5)", "regulation 29", "sast", "substantial acquisition")),
    ("analyst_rating", ("buy", "sell", "hold", "target price", "upside", "downgrade", "upgrade", "eps cuts")),
    ("results", ("results", "quarterly", "profit", "revenue", "earnings")),
    ("technical_market_activity", ("surges", "falls", "momentum", "puts", "trading", "volume")),
)


@dataclass
class EventItem:
    event_source_table: str
    event_id: int
    symbol: Optional[str]
    source: str
    source_tier: Optional[str]
    category: Optional[str]
    headline: str
    body: Optional[str]
    url: Optional[str]
    attachment_url: Optional[str]
    extracted_text: Optional[str]
    event_dt: Optional[datetime]
    publisher: Optional[str]
    match_method: str
    link_confidence: Optional[Decimal]
    is_primary: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enrich raw news/events with AI materiality and sentiment.")
    parser.add_argument("--source", choices=["all", "official", "media"], default="all")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--days-back", type=int, default=3)
    parser.add_argument("--mode", choices=["auto", "ai", "rules"], default="auto")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--sleep-seconds", type=float, default=0.2)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def load_env() -> None:
    load_dotenv(BACKEND_ROOT / ".env")
    for parent in BACKEND_ROOT.parents:
        env_path = parent / ".env"
        if env_path.exists():
            load_dotenv(env_path)


def clean_text(value: Any, max_length: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return None
    if max_length and len(text) > max_length:
        return text[:max_length]
    return text


def clamp_score(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    return round(max(0.0, min(1.0, number)), 3)


def as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item)[:100] for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()[:100]]
    return []


def event_from_row(row: Dict[str, Any]) -> EventItem:
    return EventItem(
        event_source_table=row["event_source_table"],
        event_id=int(row["event_id"]),
        symbol=clean_text(row.get("symbol"), max_length=50),
        source=clean_text(row.get("source"), max_length=100) or "unknown",
        source_tier=clean_text(row.get("source_tier"), max_length=10),
        category=clean_text(row.get("category"), max_length=120),
        headline=clean_text(row.get("headline"), max_length=1000) or "",
        body=clean_text(row.get("body"), max_length=4000),
        url=clean_text(row.get("url"), max_length=2000),
        attachment_url=clean_text(row.get("attachment_url"), max_length=2000),
        extracted_text=clean_text(row.get("extracted_text"), max_length=25000),
        event_dt=row.get("event_dt"),
        publisher=clean_text(row.get("publisher"), max_length=160),
        match_method=clean_text(row.get("match_method"), max_length=80) or "unknown",
        link_confidence=row.get("link_confidence"),
        is_primary=int(row.get("is_primary") or 0),
    )


def fetch_pending_items(source: str, limit: int, days_back: int, model_name: str) -> List[EventItem]:
    since = datetime.utcnow() - timedelta(days=days_back)
    per_source_limit = max(limit, 1)
    items: List[EventItem] = []

    params = {"since": since, "limit": per_source_limit, "model_name": model_name, "model_version": MODEL_VERSION}
    if source in ("all", "official"):
        items.extend(event_from_row(row) for row in fetch_all(OFFICIAL_PENDING_SQL, params))
    if source in ("all", "media"):
        items.extend(event_from_row(row) for row in fetch_all(MEDIA_PENDING_SQL, params))

    items.sort(key=lambda item: item.event_dt or datetime.min, reverse=True)
    return items[:limit]


def get_ai_client(mode: str):
    if mode == "rules":
        return None
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        if mode == "ai":
            raise SystemExit("GEMINI_API_KEY is required for --mode ai.")
        log.warning("GEMINI_API_KEY not set; using rules fallback.")
        return None

    from google import genai

    return genai.Client(api_key=api_key)


def classify_by_rules(item: EventItem) -> Dict[str, Any]:
    text = " ".join(part for part in [item.category, item.headline] if part).lower()
    is_context = item.event_source_table == "market_news_raw" and (
        not item.is_primary or item.match_method == "google_news_context_alias"
    )
    event_type = "market_context" if is_context else "company_update"
    for candidate, keywords in EVENT_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            event_type = candidate
            break
    if is_context and event_type not in {"regulatory_action", "corporate_action"}:
        event_type = "market_context"

    negative = any(word in text for word in NEGATIVE_WORDS)
    positive = any(word in text for word in POSITIVE_WORDS)
    if event_type in {"routine_compliance", "investor_meet", "shareholding_disclosure"} and not negative:
        positive = False
    sentiment = "neutral"
    if negative and not positive:
        sentiment = "negative"
    elif positive and not negative:
        sentiment = "positive"
    elif positive and negative:
        sentiment = "mixed"

    base_materiality = 0.25
    if item.event_source_table == "corporate_announcements_raw":
        base_materiality = 0.45
    elif item.is_primary:
        base_materiality = 0.45
    if event_type in {"order_win", "acquisition", "results", "regulatory_action"}:
        base_materiality += 0.2
    if event_type in {"litigation", "management_change"}:
        base_materiality += 0.1
    if event_type in {"analyst_rating", "technical_market_activity", "market_context"}:
        base_materiality -= 0.1
    if event_type in {"routine_compliance", "investor_meet", "shareholding_disclosure"}:
        base_materiality -= 0.25
    if "internal auditor" in text or "secretarial auditor" in text:
        base_materiality = min(base_materiality, 0.25)
    if "non-executive director" in text or "independent director" in text:
        base_materiality = min(base_materiality, 0.25)
    if "earnings call transcript" in text or "audio recording" in text:
        base_materiality = min(base_materiality, 0.25)
    if any(word in text for word in ROUTINE_WORDS):
        base_materiality = min(base_materiality, 0.15)
    if not item.is_primary and item.event_source_table == "market_news_raw":
        base_materiality -= 0.15

    risk_flags = []
    if negative:
        risk_flags.append("negative_language")
    if not item.is_primary and item.event_source_table == "market_news_raw":
        risk_flags.append("context_article")
    if item.event_source_table == "market_news_raw" and item.source_tier == "T3":
        risk_flags.append("aggregator_source")

    return {
        "event_type": event_type,
        "sentiment": sentiment,
        "materiality_score": clamp_score(base_materiality, 0.35),
        "confidence_score": clamp_score(item.link_confidence or 0.65, 0.65),
        "time_horizon": "context_only" if event_type == "market_context" else "1-3d",
        "risk_flags": risk_flags,
        "affected_drivers": [event_type],
        "summary_short": item.headline[:220],
        "summary_detailed": item.body or item.headline,
    }


def build_prompt(item: EventItem) -> str:
    extracted_text_section = f"\n\nextracted_text: {item.extracted_text}\n" if item.extracted_text else ""
    return f"""You are an Indian equity event analyst. Classify this market event for signal generation.

Return valid JSON only. No markdown.

Fields:
- event_type: one of results, order_win, acquisition, corporate_action, management_change, regulatory_action, analyst_rating, technical_market_activity, financing, litigation, investor_meet, company_update, market_context, irrelevant
- sentiment: positive, negative, neutral, mixed
- materiality_score: number 0.0 to 1.0 for likely stock-price relevance
- confidence_score: number 0.0 to 1.0 for classification confidence
- time_horizon: intraday, 1-3d, swing, long_term, context_only
- risk_flags: array of short strings
- affected_drivers: array of short strings such as earnings, valuation, liquidity, regulation, sentiment, orderbook, management, corporate_action, market_positioning
- summary_short: Write an ultra-short, punchy, professional headline (MAXIMUM 5 to 7 words). Do NOT just copy the raw text. Make it catchy and easy to read quickly.
- summary_detailed: Write a highly insightful 3 to 4 sentence paragraph. Explain the core impact, the business context, and the likely short-term effect on the stock price. If it is routine compliance, explicitly state that it is a routine regulatory filing. Never leave sentences cut off. Provide depth.

Important rules:
- Official exchange filings usually matter more than aggregator articles.
- Brokerage/list articles are context unless the symbol is the primary subject.
- Technical momentum or option activity headlines are lower materiality unless paired with official news.
- If the article is not truly about the symbol, set event_type to irrelevant and materiality_score <= 0.15.
- If 'extracted_text' is provided below, it is the full, parsed text of the official exchange filing. You MUST base your materiality, event_type, and summaries strictly on this text.
- If the provided raw headline is cut-off or incomplete, DO NOT output a cut-off summary. Infer the context and write a complete, grammatically correct sentence.

Event:
source_table: {item.event_source_table}
symbol: {item.symbol or ""}
source: {item.source}
source_tier: {item.source_tier or ""}
publisher: {item.publisher or ""}
category: {item.category or ""}
match_method: {item.match_method}
link_confidence: {item.link_confidence or ""}
is_primary_link: {item.is_primary}
datetime: {item.event_dt or ""}
headline: {item.headline}
body: {(item.body or "")[:1800]}{extracted_text_section}
"""


def extract_json(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def classify_with_ai(client: Any, item: EventItem, model: str) -> Dict[str, Any]:
    if client is None:
        classification = classify_by_rules(item)
        classification["_model_name"] = "rules"
        return classification
    try:
        response = client.models.generate_content(model=model, contents=build_prompt(item))
        payload = extract_json(response.text or "")
    except Exception as exc:
        log.warning("AI enrichment failed for %s:%s:%s: %s", item.event_source_table, item.event_id, item.symbol, exc)
        classification = classify_by_rules(item)
        risk_flags = as_list(classification.get("risk_flags"))
        risk_flags.append("ai_fallback")
        classification["risk_flags"] = risk_flags
        classification["_model_name"] = "rules"
        if "RESOURCE_EXHAUSTED" in str(exc) or "429" in str(exc):
            classification["_disable_ai_after"] = True
        return classification

    return {
        "event_type": clean_text(payload.get("event_type"), max_length=80) or "company_update",
        "sentiment": clean_text(payload.get("sentiment"), max_length=20) or "neutral",
        "materiality_score": clamp_score(payload.get("materiality_score"), 0.35),
        "confidence_score": clamp_score(payload.get("confidence_score"), 0.65),
        "time_horizon": clean_text(payload.get("time_horizon"), max_length=40) or "1-3d",
        "risk_flags": as_list(payload.get("risk_flags")),
        "affected_drivers": as_list(payload.get("affected_drivers")),
        "summary_short": clean_text(payload.get("summary_short"), max_length=500) or item.headline[:220],
        "summary_detailed": clean_text(payload.get("summary_detailed"), max_length=2000) or item.body or item.headline,
        "_model_name": model,
    }


def build_record(item: EventItem, classification: Dict[str, Any], default_model_name: str) -> Dict[str, Any]:
    model_name = classification.get("_model_name") or default_model_name
    return {
        "event_source_table": item.event_source_table,
        "event_id": item.event_id,
        "symbol": item.symbol,
        "event_type": classification["event_type"],
        "sentiment": classification["sentiment"],
        "materiality_score": classification["materiality_score"],
        "confidence_score": classification["confidence_score"],
        "time_horizon": classification["time_horizon"],
        "risk_flags_json": json.dumps(classification.get("risk_flags", []), ensure_ascii=False),
        "affected_drivers_json": json.dumps(classification.get("affected_drivers", []), ensure_ascii=False),
        "summary_short": classification["summary_short"],
        "summary_detailed": classification["summary_detailed"],
        "model_name": model_name,
        "model_version": MODEL_VERSION,
        "processed_at": datetime.utcnow(),
    }


def enrich_items(items: Iterable[EventItem], client: Any, model_name: str, sleep_seconds: float) -> List[Dict[str, Any]]:
    records = []
    active_client = client
    active_model = model_name
    for item in items:
        classification = classify_with_ai(active_client, item, active_model)
        records.append(build_record(item, classification, active_model))
        log.info(
            "%s:%s:%s -> %s %s materiality=%.3f",
            item.event_source_table,
            item.event_id,
            item.symbol or "-",
            classification["event_type"],
            classification["sentiment"],
            classification["materiality_score"],
        )
        if classification.get("_disable_ai_after"):
            active_client = None
            active_model = "rules"
            log.warning("Disabling AI for remaining items in this run; continuing with rules fallback.")
        if active_client is not None and sleep_seconds > 0:
            time.sleep(sleep_seconds)
    return records


def main() -> int:
    args = parse_args()
    if args.limit <= 0:
        raise SystemExit("--limit must be greater than zero.")

    load_env()
    client = get_ai_client(args.mode)
    model_name = args.model if client is not None else "rules"

    with track_data_load(
        pipeline_name="event_ai_enricher",
        layer_name="base",
        source_name=model_name,
        timeframe="event",
        metadata={"source": args.source, "limit": args.limit, "days_back": args.days_back, "dry_run": args.dry_run},
    ) as run:
        items = fetch_pending_items(
            source=args.source,
            limit=args.limit,
            days_back=max(args.days_back, 1),
            model_name=model_name,
        )
        records = enrich_items(items, client=client, model_name=model_name, sleep_seconds=max(args.sleep_seconds, 0))

        if args.dry_run:
            written = 0
            log.info("DRY RUN: prepared %d enrichment records.", len(records))
        else:
            written = execute_many(INSERT_SQL, records, batch_size=100)
            log.info("Stored %d event_intelligence records.", written)

        run.set_counts(rows_fetched=len(items), rows_inserted=written)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
