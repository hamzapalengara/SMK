"""Fetch official NSE corporate announcements into the base event layer."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse
import argparse
import hashlib
import json
import sys
from zoneinfo import ZoneInfo

import requests


for parent in Path(__file__).resolve().parents:
    if (parent / "core").exists():
        sys.path.insert(0, str(parent))
        break

from core.db import get_conn
from core.logging import get_logger
from core.run_tracking import track_data_load


log = get_logger(__name__)

NSE_ANNOUNCEMENTS_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
NSE_ANNOUNCEMENTS_API = "https://www.nseindia.com/api/corporate-announcements"
BSE_ANNOUNCEMENTS_PAGE = "https://www.bseindia.com/corporates/ann.html"
BSE_ANNOUNCEMENTS_API = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_ATTACHMENT_BASE = "https://www.bseindia.com/xml-data/corpfiling/AttachLive"
IST = ZoneInfo("Asia/Kolkata")

NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": NSE_ANNOUNCEMENTS_PAGE,
}

BSE_HEADERS = {
    "User-Agent": NSE_HEADERS["User-Agent"],
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": BSE_ANNOUNCEMENTS_PAGE,
    "Origin": "https://www.bseindia.com",
}

INSERT_SQL = """
INSERT IGNORE INTO corporate_announcements_raw (
    symbol, announcement_dt, trade_date, source, category,
    headline, body, url, attachment_url, raw_payload_json, content_hash
) VALUES (
    %(symbol)s, %(announcement_dt)s, %(trade_date)s, %(source)s, %(category)s,
    %(headline)s, %(body)s, %(url)s, %(attachment_url)s, %(raw_payload_json)s, %(content_hash)s
)
"""

NSE_DATETIME_FORMATS = (
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d%m%Y%H%M%S",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch official NSE corporate announcements into corporate_announcements_raw."
    )
    parser.add_argument("--limit", type=int, default=500, help="Maximum rows to process; use 0 for all rows.")
    parser.add_argument("--from-date", default=None, help="Optional start date in YYYY-MM-DD format.")
    parser.add_argument("--to-date", default=None, help="Optional end date in YYYY-MM-DD format.")
    parser.add_argument("--days-back", type=int, default=None, help="Fetch a trailing date range ending today.")
    parser.add_argument("--source", choices=["all", "nse", "bse"], default="all")
    parser.add_argument("--bse-max-pages", type=int, default=10, help="Maximum BSE pages to fetch per run.")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def parse_iso_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


def clean_text(value: Any, max_length: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if max_length and len(text) > max_length:
        return text[:max_length]
    return text


def first_text(row: Dict[str, Any], *keys: str, max_length: Optional[int] = None) -> Optional[str]:
    for key in keys:
        value = clean_text(row.get(key), max_length=max_length)
        if value:
            return value
    return None


def parse_nse_datetime(row: Dict[str, Any]) -> datetime:
    value = first_text(row, "exchdisstime", "an_dt", "broadcastdate", "dt", "date")
    if value:
        for fmt in NSE_DATETIME_FORMATS:
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
    log.warning("Could not parse announcement timestamp from row; using current time. row_keys=%s", sorted(row.keys()))
    return datetime.now()


def parse_bse_datetime(row: Dict[str, Any]) -> datetime:
    value = first_text(row, "DissemDT", "News_submission_dt", "DT_TM", "NEWS_DT")
    if value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    log.warning("Could not parse BSE announcement timestamp from row; using current time. news_id=%s", row.get("NEWSID"))
    return datetime.now(IST).replace(tzinfo=None)


def normalize_payload(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "rows", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
    raise ValueError("Unexpected NSE corporate announcements payload shape.")


def build_query_params(from_date: Optional[date], to_date: Optional[date]) -> Dict[str, str]:
    params = {"index": "equities"}
    if from_date and to_date:
        params["from_date"] = from_date.strftime("%d-%m-%Y")
        params["to_date"] = to_date.strftime("%d-%m-%Y")
    return params


def fetch_nse_rows(from_date: Optional[date], to_date: Optional[date], timeout: int = 30) -> tuple[List[Dict[str, Any]], str]:
    session = requests.Session()
    session.headers.update(NSE_HEADERS)

    warmup = session.get(NSE_ANNOUNCEMENTS_PAGE, timeout=timeout)
    warmup.raise_for_status()

    params = build_query_params(from_date, to_date)
    response = session.get(NSE_ANNOUNCEMENTS_API, params=params, timeout=timeout)
    if response.status_code in (401, 403):
        log.info("NSE API returned %s; refreshing cookies once and retrying.", response.status_code)
        session.get(NSE_ANNOUNCEMENTS_PAGE, timeout=timeout).raise_for_status()
        response = session.get(NSE_ANNOUNCEMENTS_API, params=params, timeout=timeout)
    response.raise_for_status()

    return normalize_payload(response.json()), response.url


def bse_date_value(value: Optional[date]) -> str:
    actual = value or datetime.now(IST).date()
    return actual.strftime("%Y%m%d")


def fetch_bse_rows(
    from_date: Optional[date],
    to_date: Optional[date],
    max_pages: int,
    timeout: int = 30,
) -> tuple[List[Dict[str, Any]], str]:
    session = requests.Session()
    session.headers.update(BSE_HEADERS)

    all_rows: List[Dict[str, Any]] = []
    last_url = BSE_ANNOUNCEMENTS_API
    prev_date = bse_date_value(from_date)
    end_date = bse_date_value(to_date or from_date)
    for page in range(1, max_pages + 1):
        params = {
            "pageno": page,
            "strCat": "-1",
            "strPrevDate": prev_date,
            "strScrip": "",
            "strSearch": "P",
            "strToDate": end_date,
            "strType": "C",
            "subcategory": "",
        }
        response = session.get(BSE_ANNOUNCEMENTS_API, params=params, timeout=timeout)
        response.raise_for_status()
        last_url = response.url
        payload = response.json()
        rows = payload.get("Table", []) if isinstance(payload, dict) else []
        if not rows:
            break

        all_rows.extend(row for row in rows if isinstance(row, dict))
        total_pages = int(rows[0].get("TotalPageCnt") or page)
        if page >= total_pages:
            break

    return all_rows, last_url


def valid_attachment_url(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    parsed = urlparse(value)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return value
    return None


def make_content_hash(parts: Iterable[Any]) -> str:
    joined = "|".join("" if value is None else str(value).strip() for value in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def bse_symbol_from_url(value: Optional[str], scrip_code: Any) -> Optional[str]:
    if value:
        parsed = urlparse(value)
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 3:
            symbol = parts[-2].strip().upper()
            if symbol:
                return symbol[:50]
    if scrip_code:
        return str(scrip_code).strip()[:50]
    return None


def transform_nse_row(row: Dict[str, Any]) -> Dict[str, Any]:
    announcement_dt = parse_nse_datetime(row)
    symbol = first_text(row, "symbol", "sm_symbol", "smSymbol", "SYMBOL", max_length=50)
    category = first_text(row, "desc", "category", "subject", max_length=120)
    attachment_url = valid_attachment_url(first_text(row, "attchmntFile", "attachmentFile", "fileUrl", "attchmntUrl"))
    headline = first_text(row, "attchmntText", "subject", "desc", "sm_name") or "NSE corporate announcement"
    body = first_text(row, "attchmntText", "details", "remarks", "desc")
    raw_payload_json = json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)

    content_hash = make_content_hash(
        [
            "NSE",
            symbol,
            announcement_dt.isoformat(sep=" "),
            category,
            headline,
            attachment_url,
        ]
    )

    return {
        "symbol": symbol,
        "announcement_dt": announcement_dt,
        "trade_date": announcement_dt.date(),
        "source": "NSE",
        "category": category,
        "headline": headline,
        "body": body,
        "url": attachment_url or NSE_ANNOUNCEMENTS_PAGE,
        "attachment_url": attachment_url,
        "raw_payload_json": raw_payload_json,
        "content_hash": content_hash,
    }


def transform_bse_row(row: Dict[str, Any]) -> Dict[str, Any]:
    announcement_dt = parse_bse_datetime(row)
    attachment_name = first_text(row, "ATTACHMENTNAME")
    attachment_url = f"{BSE_ATTACHMENT_BASE}/{attachment_name}" if attachment_name else None
    url = first_text(row, "NSURL") or BSE_ANNOUNCEMENTS_PAGE
    symbol = bse_symbol_from_url(url, row.get("SCRIP_CD"))
    category = first_text(row, "SUBCATNAME", "CATEGORYNAME", "ANNOUNCEMENT_TYPE", max_length=120)
    headline = first_text(row, "NEWSSUB", "HEADLINE", "MORE", "SLONGNAME") or "BSE corporate announcement"
    body = first_text(row, "MORE", "HEADLINE", "NEWSSUB")
    raw_payload_json = json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)

    content_hash = make_content_hash(
        [
            "BSE",
            row.get("NEWSID"),
            row.get("SCRIP_CD"),
            announcement_dt.isoformat(sep=" "),
            headline,
            attachment_url,
        ]
    )

    return {
        "symbol": symbol,
        "announcement_dt": announcement_dt,
        "trade_date": announcement_dt.date(),
        "source": "BSE",
        "category": category,
        "headline": headline,
        "body": body,
        "url": url,
        "attachment_url": attachment_url,
        "raw_payload_json": raw_payload_json,
        "content_hash": content_hash,
    }


def transform_rows(rows: Iterable[Dict[str, Any]], limit: int, source: str) -> List[Dict[str, Any]]:
    records_by_hash: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        record = transform_bse_row(row) if source == "BSE" else transform_nse_row(row)
        records_by_hash.setdefault(record["content_hash"], record)
        if limit > 0 and len(records_by_hash) >= limit:
            break
    return list(records_by_hash.values())


def insert_records(records: List[Dict[str, Any]], batch_size: int = 250) -> int:
    if not records:
        return 0

    inserted = 0
    with get_conn() as conn:
        cursor = conn.cursor()
        try:
            for start in range(0, len(records), batch_size):
                batch = records[start : start + batch_size]
                cursor.executemany(INSERT_SQL, batch)
                inserted += cursor.rowcount
                conn.commit()
            return inserted
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()


def resolve_date_range(args: argparse.Namespace) -> tuple[Optional[date], Optional[date]]:
    if args.days_back is not None:
        if args.days_back < 0:
            raise SystemExit("--days-back must be zero or greater.")
        end = parse_iso_date(args.to_date) or datetime.now(IST).date()
        return end - timedelta(days=args.days_back), end

    from_date = parse_iso_date(args.from_date)
    to_date = parse_iso_date(args.to_date)
    if bool(from_date) != bool(to_date):
        raise SystemExit("Use --from-date and --to-date together, or use --days-back.")
    if from_date and to_date and from_date > to_date:
        raise SystemExit("--from-date cannot be after --to-date.")
    return from_date, to_date


def main() -> int:
    args = parse_args()
    from_date, to_date = resolve_date_range(args)
    sources = ["NSE", "BSE"] if args.source == "all" else [args.source.upper()]

    with track_data_load(
        pipeline_name="corporate_announcements_fetcher",
        layer_name="base",
        source_name=",".join(sources),
        timeframe="event",
        target_date=to_date,
        metadata={
            "limit": args.limit,
            "from_date": from_date,
            "to_date": to_date,
            "source": args.source,
            "bse_max_pages": args.bse_max_pages,
            "dry_run": args.dry_run,
        },
    ) as run:
        source_stats: Dict[str, Dict[str, Any]] = {}
        all_records: List[Dict[str, Any]] = []
        total_rows = 0

        for source in sources:
            if source == "BSE":
                rows, request_url = fetch_bse_rows(
                    from_date=from_date,
                    to_date=to_date,
                    max_pages=max(args.bse_max_pages, 1),
                )
            else:
                rows, request_url = fetch_nse_rows(from_date=from_date, to_date=to_date)
            records = transform_rows(rows, limit=args.limit, source=source)
            all_records.extend(records)
            total_rows += len(rows)
            source_stats[source] = {
                "request_url": request_url,
                "rows_available": len(rows),
                "unique_records": len(records),
            }

        run.add_metadata(source_stats=source_stats, unique_records=len(all_records))

        if args.dry_run:
            inserted = 0
            log.info("DRY RUN: fetched %d rows and prepared %d records across %s.", total_rows, len(all_records), ",".join(sources))
        else:
            inserted = insert_records(all_records)
            log.info(
                "Fetched %d rows, prepared %d records, inserted %d new records across %s.",
                total_rows,
                len(all_records),
                inserted,
                ",".join(sources),
            )

        run.set_counts(rows_fetched=total_rows, rows_inserted=inserted)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
