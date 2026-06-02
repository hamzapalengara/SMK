"""
nse_backfill.py
───────────────
Backfills historical NSE Bhavcopy data into the MySQL database for a given
date range. Reuses all fetch/clean/upsert logic from nse_fetcher.py.

Usage
─────
    # Backfill from Jan 20 2026 to Feb 26 2026
    python3 nse_backfill.py --from 20012026 --to 26022026

    # Dry run (no DB writes)
    python3 nse_backfill.py --from 20012026 --to 26022026 --dry-run

Notes
─────
- Weekends are skipped automatically.
- 404 responses (market holidays) are skipped gracefully.
- Upsert is idempotent — safe to re-run over already-loaded dates.
"""

import argparse
import logging
import sys
from datetime import date, timedelta

from dotenv import load_dotenv

# Reuse everything from nse_fetcher
from nse_fetcher import (
    fetch_csv,
    clean_dataframe,
    to_dict_list,
    upsert_to_db,
    log,
)


def parse_args():
    p = argparse.ArgumentParser(
        description="Backfill NSE Bhavcopy into MySQL for a date range."
    )
    p.add_argument(
        "--from", dest="date_from", metavar="DDMMYYYY", required=True,
        help="Start date (inclusive), e.g. 20012026",
    )
    p.add_argument(
        "--to", dest="date_to", metavar="DDMMYYYY", required=True,
        help="End date (inclusive), e.g. 26022026",
    )
    p.add_argument(
        "--dry-run", action="store_true",
        help="Download & parse but skip writing to the database.",
    )
    return p.parse_args()


def parse_date(s: str) -> date:
    try:
        dd, mm, yyyy = int(s[:2]), int(s[2:4]), int(s[4:])
        return date(yyyy, mm, dd)
    except (ValueError, IndexError):
        print(f"ERROR: Invalid date format '{s}'. Expected DDMMYYYY e.g. 20012026.")
        sys.exit(1)


def trading_days(start: date, end: date):
    """Yield each weekday (Mon–Fri) between start and end inclusive."""
    current = start
    while current <= end:
        if current.weekday() < 5:  # 0=Mon … 4=Fri
            yield current
        current += timedelta(days=1)


def main():
    load_dotenv()
    args = parse_args()

    date_from = parse_date(args.date_from)
    date_to   = parse_date(args.date_to)

    if date_from > date_to:
        print("ERROR: --from date must be before --to date.")
        sys.exit(1)

    days = list(trading_days(date_from, date_to))
    log.info("Backfill range: %s → %s  (%d weekdays to attempt)", date_from, date_to, len(days))
    if args.dry_run:
        log.info("DRY RUN — no data will be written to the database.")

    success, skipped, failed = 0, 0, 0

    for d in days:
        log.info("─── %s ───────────────────────────────────────", d)
        df = fetch_csv(d)

        if df is None:
            log.info("Skipped %s (no file / holiday).", d)
            skipped += 1
            continue

        if df.empty:
            log.warning("Empty CSV for %s — skipping.", d)
            skipped += 1
            continue

        df = clean_dataframe(df)
        if df.empty:
            log.warning("Empty DataFrame after cleaning for %s — skipping.", d)
            skipped += 1
            continue

        if args.dry_run:
            log.info("DRY RUN — would upsert %d rows for %s.", len(df), d)
            success += 1
            continue

        try:
            upsert_to_db(to_dict_list(df))
            success += 1
        except Exception as exc:
            log.error("Failed to upsert %s: %s", d, exc)
            failed += 1

    log.info("")
    log.info("══════════════════════════════════════════")
    log.info("Backfill complete.")
    log.info("  Loaded  : %d days", success)
    log.info("  Skipped : %d days (holidays / no file)", skipped)
    log.info("  Failed  : %d days (errors)", failed)
    log.info("══════════════════════════════════════════")


if __name__ == "__main__":
    main()
