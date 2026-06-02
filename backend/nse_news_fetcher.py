"""
nse_news_fetcher.py
───────────────────
Fetches market and stock-specific news, summarizes with Gemini Flash,
stores in stock_news table.

Sources:
  - yfinance .news  — stock-specific news for signal-active stocks
  - Google News RSS — general market news (Nifty, Sensex, NSE)

Cron: */30 * * * 1-5  (every 30 min on weekdays)
"""

import logging
import os
import sys
import time
import hashlib
from datetime import datetime, timedelta

import feedparser
import mysql.connector
import yfinance as yf
from google import genai
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout),
              logging.FileHandler("nse_news.log", encoding="utf-8")],
)
log = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
GEMINI_MODEL     = "gemini-2.5-flash-lite"
MAX_NEWS_AGE_H   = 24        # ignore news older than 24 hours
MAX_STOCKS       = 50        # max signal-active stocks to fetch news for
KEEP_DAYS        = 3         # retain news for 3 days
SLEEP_BETWEEN    = 1         # seconds between Gemini calls

MARKET_RSS_FEEDS = [
    ("ET Markets",      "https://economictimes.indiatimes.com/markets/rss.cms"),
    ("Moneycontrol",    "https://www.moneycontrol.com/rss/marketreports.xml"),
    ("Google News NSE", "https://news.google.com/rss/search?q=NSE+Nifty+stock+market+India&hl=en-IN&gl=IN&ceid=IN:en"),
]

# ── DDL ───────────────────────────────────────────────────────────────────────
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS stock_news (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol        VARCHAR(20)   DEFAULT NULL,
    headline      TEXT          NOT NULL,
    summary       TEXT,
    source        VARCHAR(100),
    url           TEXT,
    published_at  DATETIME,
    sentiment     VARCHAR(10)   DEFAULT 'neutral',
    news_hash     VARCHAR(64)   UNIQUE,
    created_at    DATETIME      DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_symbol      (symbol),
    INDEX idx_published   (published_at DESC),
    INDEX idx_sentiment   (sentiment)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

INSERT_SQL = """
INSERT IGNORE INTO stock_news
    (symbol, headline, summary, source, url, published_at, sentiment, news_hash)
VALUES
    (%s, %s, %s, %s, %s, %s, %s, %s)
"""

# ── DB ────────────────────────────────────────────────────────────────────────
def get_conn():
    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connection_timeout=30,
        charset="utf8mb4",
        autocommit=False,
    )

def ensure_table(conn):
    cur = conn.cursor()
    cur.execute(CREATE_TABLE_SQL)
    conn.commit()
    cur.close()

def cleanup_old(conn):
    cur = conn.cursor()
    cur.execute("DELETE FROM stock_news WHERE created_at < DATE_SUB(NOW(), INTERVAL %s DAY)", (KEEP_DAYS,))
    deleted = cur.rowcount
    conn.commit()
    cur.close()
    if deleted:
        log.info("Cleaned up %d old news rows.", deleted)

def get_existing_hashes(conn):
    cur = conn.cursor()
    cur.execute("SELECT news_hash FROM stock_news WHERE created_at > DATE_SUB(NOW(), INTERVAL 2 DAY)")
    hashes = {r[0] for r in cur.fetchall()}
    cur.close()
    return hashes

def get_signal_active_symbols(conn):
    cur = conn.cursor()
    cur.execute("""
        SELECT symbol FROM stock_signals
        WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
          AND signal_active = 1
        ORDER BY symbol
        LIMIT %s
    """, (MAX_STOCKS,))
    symbols = [r[0] for r in cur.fetchall()]
    cur.close()
    return symbols

# ── Gemini ────────────────────────────────────────────────────────────────────
def init_gemini():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        log.error("GEMINI_API_KEY not set.")
        sys.exit(1)
    return genai.Client(api_key=api_key)

def summarize_news(client, headline, body=""):
    prompt = f"""You are a financial news summarizer for Indian stock market investors.
Write ONE plain sentence (max 20 words) stating the actual market fact or event.
Rules:
- State what happened, NOT what the article is about.
- Never say "this article", "this report", "this news" or describe the article itself.
- If it is a list article (top gainers/losers etc.), state what it signals about the market mood.
- Classify sentiment as: positive, negative, or neutral.
Respond in this exact format:
SUMMARY: <one sentence>
SENTIMENT: <positive|negative|neutral>

Headline: {headline}
{f'Details: {body[:500]}' if body else ''}"""
    try:
        response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
        text = response.text.strip()
        summary = ""
        sentiment = "neutral"
        for line in text.splitlines():
            if line.startswith("SUMMARY:"):
                summary = line.replace("SUMMARY:", "").strip()
            elif line.startswith("SENTIMENT:"):
                s = line.replace("SENTIMENT:", "").strip().lower()
                if s in ("positive", "negative", "neutral"):
                    sentiment = s
        return summary or headline[:200], sentiment
    except Exception as e:
        log.warning("Gemini error: %s", e)
        return headline[:200], "neutral"

# ── Helpers ───────────────────────────────────────────────────────────────────
def make_hash(url, headline):
    return hashlib.sha256(f"{url}{headline}".encode()).hexdigest()[:64]

def parse_published(entry):
    """Parse published date from RSS entry, return datetime or now."""
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t:
            try:
                return datetime(*t[:6])
            except Exception:
                pass
    return datetime.utcnow()

def is_too_old(pub_dt):
    return pub_dt < datetime.utcnow() - timedelta(hours=MAX_NEWS_AGE_H)

# ── Fetch market RSS news ─────────────────────────────────────────────────────
def fetch_market_news():
    items = []
    for source_name, url in MARKET_RSS_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:10]:
                headline = entry.get("title", "").strip()
                link     = entry.get("link", "")
                pub_dt   = parse_published(entry)
                if not headline or is_too_old(pub_dt):
                    continue
                body = entry.get("summary", "") or entry.get("description", "")
                items.append({
                    "symbol":       None,
                    "headline":     headline,
                    "body":         body,
                    "source":       source_name,
                    "url":          link,
                    "published_at": pub_dt,
                })
            log.info("RSS [%s]: %d items", source_name, len(feed.entries))
        except Exception as e:
            log.warning("RSS fetch failed [%s]: %s", source_name, e)
    return items

# ── Fetch stock-specific news via yfinance ────────────────────────────────────
def fetch_stock_news(symbols):
    items = []
    for sym in symbols:
        try:
            ticker = yf.Ticker(f"{sym}.NS")
            news = ticker.news or []
            for n in news[:5]:
                headline = n.get("title", "").strip()
                url      = n.get("link", "") or n.get("url", "")
                pub_ts   = n.get("providerPublishTime", 0)
                pub_dt   = datetime.utcfromtimestamp(pub_ts) if pub_ts else datetime.utcnow()
                if not headline or is_too_old(pub_dt):
                    continue
                items.append({
                    "symbol":       sym,
                    "headline":     headline,
                    "body":         "",
                    "source":       n.get("publisher", "yfinance"),
                    "url":          url,
                    "published_at": pub_dt,
                })
        except Exception as e:
            log.debug("yfinance news failed [%s]: %s", sym, e)
    log.info("yfinance stock news: %d items for %d symbols", len(items), len(symbols))
    return items

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    log.info("=" * 60)
    log.info("NSE News Fetcher  model=%s", GEMINI_MODEL)
    log.info("=" * 60)

    conn = get_conn()
    ensure_table(conn)
    cleanup_old(conn)

    existing_hashes = get_existing_hashes(conn)
    symbols = get_signal_active_symbols(conn)
    log.info("Signal-active symbols: %d", len(symbols))

    model = init_gemini()

    # Gather all news items
    all_items = fetch_market_news() + fetch_stock_news(symbols)
    log.info("Total raw items: %d", len(all_items))

    # Deduplicate and summarize
    cur = conn.cursor()
    written = 0
    skipped = 0
    for item in all_items:
        h = make_hash(item["url"], item["headline"])
        if h in existing_hashes:
            skipped += 1
            continue
        existing_hashes.add(h)

        summary, sentiment = summarize_news(model, item["headline"], item["body"])
        time.sleep(SLEEP_BETWEEN)

        cur.execute(INSERT_SQL, (
            item["symbol"],
            item["headline"][:500],
            summary,
            item["source"],
            item["url"][:1000] if item["url"] else None,
            item["published_at"].strftime("%Y-%m-%d %H:%M:%S"),
            sentiment,
            h,
        ))
        conn.commit()
        written += 1
        log.info("  [%s] %s → %s (%s)",
                 item["symbol"] or "MARKET", item["headline"][:60], summary[:60], sentiment)

    cur.close()
    conn.close()
    log.info("Done. Written: %d  Skipped (duplicate): %d", written, skipped)

if __name__ == "__main__":
    main()
