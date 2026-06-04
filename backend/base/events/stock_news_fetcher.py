"""Fetch stock-specific media news into the raw event/news layer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import quote_plus
import argparse
import hashlib
import json
import re
import sys
import time

import feedparser


for parent in Path(__file__).resolve().parents:
    if (parent / "core").exists():
        sys.path.insert(0, str(parent))
        break

from core.db import fetch_all, get_conn
from core.logging import get_logger
from core.run_tracking import track_data_load


log = get_logger(__name__)

GOOGLE_NEWS_SOURCE = "Google News RSS"
GOOGLE_NEWS_TIER = "T3"
GOOGLE_NEWS_BASE = "https://news.google.com/rss/search"

INSERT_ALIAS_SQL = """
INSERT INTO symbol_aliases (symbol, alias_text, alias_type, source, is_active)
VALUES (%(symbol)s, %(alias_text)s, %(alias_type)s, %(source)s, 1)
ON DUPLICATE KEY UPDATE
    source = VALUES(source),
    is_active = 1,
    updated_at = CURRENT_TIMESTAMP
"""

INSERT_NEWS_SQL = """
INSERT IGNORE INTO market_news_raw (
    source, source_tier, publisher, headline, body, url,
    published_at, raw_payload_json, content_hash, language, country
) VALUES (
    %(source)s, %(source_tier)s, %(publisher)s, %(headline)s, %(body)s, %(url)s,
    %(published_at)s, %(raw_payload_json)s, %(content_hash)s, %(language)s, %(country)s
)
"""

INSERT_LINK_SQL = """
INSERT IGNORE INTO event_symbol_links (
    event_source_table, event_id, symbol, company_name,
    match_method, confidence, is_primary
) VALUES (
    'market_news_raw', %(event_id)s, %(symbol)s, %(company_name)s,
    %(match_method)s, %(confidence)s, %(is_primary)s
)
"""

DELETE_GOOGLE_LINK_SQL = """
DELETE FROM event_symbol_links
WHERE event_source_table = 'market_news_raw'
  AND event_id = %(event_id)s
  AND symbol = %(symbol)s
  AND match_method LIKE 'google_news_%%'
"""

SIGNAL_ACTIVE_SQL = """
SELECT symbol
FROM stock_signals
WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
  AND signal_active = 1
ORDER BY symbol
"""

SYMBOL_SOURCE_SQL = """
SELECT sm.symbol,
       sm.company_name,
       m.index_label,
       m.sector,
       CASE WHEN active.symbol IS NULL THEN 0 ELSE 1 END AS signal_active
FROM stock_master sm
LEFT JOIN nse_index_map m ON sm.symbol = m.symbol
LEFT JOIN (
    SELECT symbol
    FROM stock_signals
    WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
      AND signal_active = 1
) active ON sm.symbol = active.symbol
WHERE sm.company_name IS NOT NULL
  AND sm.company_name <> ''
ORDER BY
    CASE WHEN active.symbol IS NULL THEN 1 ELSE 0 END,
    CASE m.index_label
        WHEN 'N50' THEN 1
        WHEN 'NXT50' THEN 2
        WHEN 'MIDCAP' THEN 3
        WHEN 'SMLCAP' THEN 4
        WHEN 'N500' THEN 5
        ELSE 9
    END,
    sm.symbol
LIMIT %(limit)s
"""

COMPANY_SUFFIX_RE = re.compile(
    r"\b("
    r"limited|ltd|ltd\.|private|pvt|pvt\.|company|co\.|co|corporation|corp\.|corp|"
    r"industries|industry"
    r")\b",
    flags=re.IGNORECASE,
)

GENERIC_SINGLE_WORD_ALIASES = {
    "eternal",
    "future",
    "idea",
    "global",
    "network",
    "central",
    "union",
    "yes",
}

CONTEXT_HEADLINE_PATTERNS = (
    "stocks to watch",
    "stock picks",
    "buy, sell or hold",
    "buy sell or hold",
    "brokerage radar",
    "top picks",
    "top gainers",
    "top losers",
    "dividend watch",
    "ex-dividend stocks",
    "among top",
    "among stocks",
    "target prices",
    "nifty 50",
    "sensex",
    "bank nifty",
)


@dataclass
class SymbolProfile:
    symbol: str
    company_name: str
    index_label: Optional[str]
    sector: Optional[str]
    signal_active: bool
    aliases: List[str]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch stock-specific media news into market_news_raw.")
    parser.add_argument("--max-symbols", type=int, default=75)
    parser.add_argument("--max-entries-per-symbol", type=int, default=4)
    parser.add_argument("--max-age-hours", type=int, default=36)
    parser.add_argument("--sleep-seconds", type=float, default=0.2)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def clean_text(value: Any, max_length: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return None
    if max_length and len(text) > max_length:
        return text[:max_length]
    return text


def normalize_company_alias(value: str) -> Optional[str]:
    text = re.sub(r"[,&()]", " ", value)
    text = COMPANY_SUFFIX_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" .,-")
    if len(text) < 4:
        return None
    return text


def unique_aliases(company_name: str, symbol: str) -> List[str]:
    candidates = [company_name]
    ltd_variant = re.sub(r"\bLimited\b", "Ltd", company_name, flags=re.IGNORECASE)
    if ltd_variant != company_name:
        candidates.append(ltd_variant)

    normalized = normalize_company_alias(company_name)
    if normalized:
        tokens = normalized.split()
        is_generic_single = len(tokens) == 1 and normalized.lower() in GENERIC_SINGLE_WORD_ALIASES
        if len(tokens) > 1 or not is_generic_single:
            candidates.append(normalized)

    symbol_like_alias = symbol.replace("-", " ").strip()
    if len(symbol_like_alias) >= 4 and symbol_like_alias.lower() not in GENERIC_SINGLE_WORD_ALIASES:
        candidates.append(symbol_like_alias)

    seen = set()
    aliases = []
    for candidate in candidates:
        cleaned = clean_text(candidate)
        key = cleaned.lower() if cleaned else ""
        if cleaned and key not in seen:
            seen.add(key)
            aliases.append(cleaned)
    return aliases[:3]


def visible_search_aliases(aliases: List[str]) -> List[str]:
    filtered = []
    for alias in aliases:
        tokens = alias.split()
        if len(tokens) == 1 and alias.lower() in GENERIC_SINGLE_WORD_ALIASES:
            continue
        filtered.append(alias)
    return filtered or aliases[:1]


def is_context_headline(headline: str) -> bool:
    lowered = headline.lower()
    return any(pattern in lowered for pattern in CONTEXT_HEADLINE_PATTERNS)


def link_quality(headline: str, matched_alias: str, matched_in_headline: bool) -> tuple[str, float, int]:
    if is_context_headline(headline):
        return "google_news_context_alias", 0.58 if matched_in_headline else 0.48, 0
    if matched_in_headline:
        return "google_news_primary_alias", 0.90, 1
    return "google_news_body_alias", 0.68, 0


def load_symbol_profiles(limit: int) -> List[SymbolProfile]:
    rows = fetch_all(SYMBOL_SOURCE_SQL, {"limit": limit})
    profiles = []
    for row in rows:
        symbol = clean_text(row.get("symbol"), max_length=50)
        company_name = clean_text(row.get("company_name"), max_length=255)
        if not symbol or not company_name:
            continue
        aliases = unique_aliases(company_name, symbol)
        if not aliases:
            continue
        profiles.append(
            SymbolProfile(
                symbol=symbol,
                company_name=company_name,
                index_label=clean_text(row.get("index_label"), max_length=20),
                sector=clean_text(row.get("sector"), max_length=120),
                signal_active=bool(row.get("signal_active")),
                aliases=aliases,
            )
        )
    return profiles


def sync_symbol_aliases(profiles: Iterable[SymbolProfile]) -> int:
    records = []
    for profile in profiles:
        for idx, alias in enumerate(profile.aliases):
            records.append(
                {
                    "symbol": profile.symbol,
                    "alias_text": alias,
                    "alias_type": "company_name" if idx == 0 else "company_short_name",
                    "source": "stock_news_fetcher",
                }
            )
    if not records:
        return 0

    written = 0
    with get_conn() as conn:
        cursor = conn.cursor()
        try:
            cursor.executemany(INSERT_ALIAS_SQL, records)
            written = cursor.rowcount
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    return written


def parse_published(entry: Any) -> datetime:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = getattr(entry, attr, None)
        if parsed:
            try:
                return datetime(*parsed[:6])
            except Exception:
                pass
    return datetime.utcnow()


def publisher_from_entry(entry: Any) -> Optional[str]:
    source = entry.get("source") if hasattr(entry, "get") else None
    if isinstance(source, dict):
        return clean_text(source.get("title"), max_length=160)
    return clean_text(getattr(source, "title", None), max_length=160)


def make_google_news_url(aliases: List[str], max_age_hours: int) -> str:
    phrase_query = " OR ".join(f'"{alias}"' for alias in visible_search_aliases(aliases))
    when = "1d" if max_age_hours <= 36 else f"{max(1, round(max_age_hours / 24))}d"
    query = f"({phrase_query}) (stock OR shares OR NSE OR BSE) when:{when}"
    return f"{GOOGLE_NEWS_BASE}?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"


def contains_alias(text: str, aliases: Iterable[str]) -> Optional[str]:
    lowered = text.lower()
    for alias in aliases:
        if alias.lower() in lowered:
            return alias
    return None


def make_content_hash(source: str, url: Optional[str], headline: str) -> str:
    text = "|".join([source, url or "", headline])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def raw_payload(entry: Any, profile: SymbolProfile, matched_alias: str) -> str:
    payload = dict(entry)
    payload["_matched_symbol"] = profile.symbol
    payload["_matched_alias"] = matched_alias
    payload["_company_name"] = profile.company_name
    return json.dumps(payload, ensure_ascii=False, default=str, sort_keys=True)


def collect_news_items(
    profiles: Iterable[SymbolProfile],
    max_entries_per_symbol: int,
    max_age_hours: int,
    sleep_seconds: float,
) -> tuple[Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]], int]:
    cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)
    news_by_hash: Dict[str, Dict[str, Any]] = {}
    links_by_hash: Dict[str, List[Dict[str, Any]]] = {}
    scanned = 0

    for profile in profiles:
        url = make_google_news_url(profile.aliases, max_age_hours=max_age_hours)
        try:
            feed = feedparser.parse(url)
        except Exception as exc:
            log.warning("Google News RSS fetch failed for %s: %s", profile.symbol, exc)
            continue

        accepted_for_symbol = 0
        for entry in feed.entries:
            if accepted_for_symbol >= max_entries_per_symbol:
                break
            scanned += 1
            headline = clean_text(entry.get("title"), max_length=1000)
            link = clean_text(entry.get("link"), max_length=2000)
            body = clean_text(entry.get("summary") or entry.get("description"), max_length=4000)
            published_at = parse_published(entry)
            if not headline or published_at < cutoff:
                continue

            search_text = " ".join(part for part in [headline, body] if part)
            matched_alias = contains_alias(search_text, profile.aliases)
            if not matched_alias:
                continue

            content_hash = make_content_hash(GOOGLE_NEWS_SOURCE, link, headline)
            if content_hash not in news_by_hash:
                news_by_hash[content_hash] = {
                    "source": GOOGLE_NEWS_SOURCE,
                    "source_tier": GOOGLE_NEWS_TIER,
                    "publisher": publisher_from_entry(entry),
                    "headline": headline,
                    "body": body,
                    "url": link,
                    "published_at": published_at,
                    "raw_payload_json": raw_payload(entry, profile, matched_alias),
                    "content_hash": content_hash,
                    "language": "en",
                    "country": "IN",
                }

            matched_in_headline = matched_alias.lower() in headline.lower()
            match_method, confidence, is_primary = link_quality(headline, matched_alias, matched_in_headline)
            links_by_hash.setdefault(content_hash, []).append(
                {
                    "symbol": profile.symbol,
                    "company_name": profile.company_name,
                    "match_method": match_method,
                    "confidence": confidence,
                    "is_primary": is_primary,
                }
            )
            accepted_for_symbol += 1

        log.info("Google News [%s]: %d accepted from %d feed entries.", profile.symbol, accepted_for_symbol, len(feed.entries))
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    return news_by_hash, links_by_hash, scanned


def persist_news(news_by_hash: Dict[str, Dict[str, Any]], links_by_hash: Dict[str, List[Dict[str, Any]]]) -> tuple[int, int]:
    if not news_by_hash:
        return 0, 0

    inserted_news = 0
    inserted_links = 0
    with get_conn() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            for content_hash, record in news_by_hash.items():
                cursor.execute(INSERT_NEWS_SQL, record)
                inserted_news += cursor.rowcount
                cursor.execute(
                    "SELECT id FROM market_news_raw WHERE content_hash = %(content_hash)s",
                    {"content_hash": content_hash},
                )
                row = cursor.fetchone()
                if not row:
                    continue
                event_id = row["id"]
                for link in links_by_hash.get(content_hash, []):
                    cursor.execute(DELETE_GOOGLE_LINK_SQL, {**link, "event_id": event_id})
                    cursor.execute(INSERT_LINK_SQL, {**link, "event_id": event_id})
                    inserted_links += cursor.rowcount
            conn.commit()
            return inserted_news, inserted_links
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()


def main() -> int:
    args = parse_args()
    if args.max_symbols <= 0:
        raise SystemExit("--max-symbols must be greater than zero.")

    with track_data_load(
        pipeline_name="stock_news_fetcher",
        layer_name="base",
        source_name=GOOGLE_NEWS_SOURCE,
        timeframe="event",
        metadata={
            "max_symbols": args.max_symbols,
            "max_entries_per_symbol": args.max_entries_per_symbol,
            "max_age_hours": args.max_age_hours,
            "dry_run": args.dry_run,
        },
    ) as run:
        profiles = load_symbol_profiles(args.max_symbols)
        alias_writes = 0 if args.dry_run else sync_symbol_aliases(profiles)
        news_by_hash, links_by_hash, scanned = collect_news_items(
            profiles=profiles,
            max_entries_per_symbol=max(args.max_entries_per_symbol, 1),
            max_age_hours=max(args.max_age_hours, 1),
            sleep_seconds=max(args.sleep_seconds, 0),
        )

        if args.dry_run:
            inserted_news = 0
            inserted_links = 0
            log.info(
                "DRY RUN: %d profiles, %d scanned entries, %d unique stock news items, %d symbol links.",
                len(profiles),
                scanned,
                len(news_by_hash),
                sum(len(value) for value in links_by_hash.values()),
            )
        else:
            inserted_news, inserted_links = persist_news(news_by_hash, links_by_hash)
            log.info(
                "Stored %d new stock-news rows and %d new symbol links from %d scanned entries.",
                inserted_news,
                inserted_links,
                scanned,
            )

        run.add_metadata(
            symbol_profiles=len(profiles),
            alias_writes=alias_writes,
            unique_news_items=len(news_by_hash),
            symbol_links=sum(len(value) for value in links_by_hash.values()),
        )
        run.set_counts(rows_fetched=scanned, rows_inserted=inserted_news, rows_updated=inserted_links)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
