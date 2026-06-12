"""Extract text from official corporate announcement attachments."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pypdf
import requests

for parent in Path(__file__).resolve().parents:
    if (parent / "core").exists():
        sys.path.insert(0, str(parent))
        break

from core.db import get_conn, fetch_all
from core.logging import get_logger
from core.run_tracking import track_data_load

log = get_logger(__name__)

# Re-use headers from fetcher to bypass blocks
NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0 Safari/537.36"
    ),
    "Accept": "application/pdf,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements",
}

BSE_HEADERS = {
    "User-Agent": NSE_HEADERS["User-Agent"],
    "Accept": "application/pdf,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.bseindia.com/corporates/ann.html",
}

# Determine data root directory
PROJECT_ROOT = Path(__file__).resolve().parents[3]
ATTACHMENTS_DIR = PROJECT_ROOT / "data" / "attachments"

SELECT_PENDING_SQL = """
SELECT id, source, announcement_dt, content_hash, attachment_url
FROM corporate_announcements_raw
WHERE attachment_url IS NOT NULL
  AND is_text_extracted = 0
ORDER BY announcement_dt DESC
LIMIT %(limit)s
"""

UPDATE_EXTRACTED_SQL = """
UPDATE corporate_announcements_raw
SET local_attachment_path = %(local_attachment_path)s,
    extracted_text = %(extracted_text)s,
    is_text_extracted = 1
WHERE id = %(id)s
"""

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download PDFs and extract text.")
    parser.add_argument("--limit", type=int, default=50, help="Max rows to process.")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def get_local_path(announcement_dt: datetime, content_hash: str) -> Path:
    """Create a structured directory path for the attachment based on its date."""
    year_str = announcement_dt.strftime("%Y")
    month_str = announcement_dt.strftime("%m")
    day_str = announcement_dt.strftime("%d")
    
    dir_path = ATTACHMENTS_DIR / year_str / month_str / day_str
    dir_path.mkdir(parents=True, exist_ok=True)
    
    return dir_path / f"{content_hash}.pdf"


def download_pdf(source: str, url: str, local_path: Path) -> bool:
    """Download the PDF from the exchange. Returns True if successful."""
    if local_path.exists() and local_path.stat().st_size > 0:
        return True
        
    session = requests.Session()
    timeout = 30
    
    try:
        if source.upper() == "NSE":
            session.headers.update(NSE_HEADERS)
            # Warm up session to get cookies
            warmup_url = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
            session.get(warmup_url, timeout=timeout)
            
            response = session.get(url, timeout=timeout)
            if response.status_code in (401, 403):
                # Retry once
                session.get(warmup_url, timeout=timeout)
                response = session.get(url, timeout=timeout)
                
        else:
            session.headers.update(BSE_HEADERS)
            response = session.get(url, timeout=timeout)
            
        response.raise_for_status()
        
        # Verify it's actually a PDF and not an HTML error page
        content_type = response.headers.get("Content-Type", "")
        if "text/html" in content_type and not url.lower().endswith(".html"):
            log.warning(f"URL {url} returned HTML instead of PDF. Possibly blocked.")
            return False
            
        with open(local_path, "wb") as f:
            f.write(response.content)
            
        return True
        
    except Exception as e:
        log.warning(f"Failed to download attachment from {url}: {e}")
        return False


def extract_text_from_pdf(local_path: Path) -> Optional[str]:
    """Extract text from the local PDF file."""
    try:
        reader = pypdf.PdfReader(str(local_path))
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
                
        full_text = "\n".join(text_parts).strip()
        
        # Clean up excessive whitespace
        full_text = " ".join(full_text.split())
        
        return full_text if full_text else None
        
    except Exception as e:
        log.warning(f"Failed to extract text from {local_path}: {e}")
        return None


def process_pending_attachments(limit: int, dry_run: bool) -> tuple[int, int, int]:
    """Process pending PDFs and return counts."""
    rows = fetch_all(SELECT_PENDING_SQL, {"limit": limit})
    if not rows:
        return 0, 0, 0
        
    processed = 0
    downloaded = 0
    extracted = 0
    
    with get_conn() as conn:
        cursor = conn.cursor()
        
        for row in rows:
            row_id = row["id"]
            source = row["source"]
            announcement_dt = row["announcement_dt"]
            content_hash = row["content_hash"]
            url = row["attachment_url"]
            
            local_path = get_local_path(announcement_dt, content_hash)
            
            if dry_run:
                log.info(f"DRY RUN: Would download {url} to {local_path}")
                processed += 1
                continue
                
            success = download_pdf(source, url, local_path)
            if success:
                downloaded += 1
                
            text = None
            if local_path.exists() and local_path.stat().st_size > 0:
                text = extract_text_from_pdf(local_path)
                if text:
                    extracted += 1
                    
            # Update DB even if text is None (e.g. image-based PDF or download failed)
            # This prevents us from retrying the same broken PDF infinitely
            rel_path = str(local_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
            
            conn.ping(reconnect=True, attempts=3, delay=1)
            cursor.execute(UPDATE_EXTRACTED_SQL, {
                "id": row_id,
                "local_attachment_path": rel_path if success else None,
                "extracted_text": text
            })
            
            conn.commit()
            processed += 1
            
        cursor.close()
        
    return processed, downloaded, extracted


def main() -> int:
    args = parse_args()
    
    with track_data_load(
        pipeline_name="event_text_extractor",
        layer_name="base",
        source_name="NSE,BSE",
        timeframe="event",
        metadata={"limit": args.limit, "dry_run": args.dry_run}
    ) as run:
        
        processed, downloaded, extracted = process_pending_attachments(
            limit=args.limit,
            dry_run=args.dry_run
        )
        
        if args.dry_run:
            log.info(f"DRY RUN: Found {len(fetch_all(SELECT_PENDING_SQL, {'limit': args.limit}))} pending PDFs.")
        else:
            log.info(f"Processed {processed} rows. Downloaded {downloaded} PDFs. Extracted text from {extracted} PDFs.")
            
        run.set_counts(rows_fetched=processed, rows_updated=processed)
        run.add_metadata(downloaded=downloaded, extracted=extracted)
        
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
