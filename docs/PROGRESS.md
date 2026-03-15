# NSE Pipeline — Progress & Change Log

## Session: 2026-03-15 (Web App & Structure)

---

## 1. Local Development Structure & Git
- Refactored the flat project into isolated subdirectories (`api/`, `backend/`, `webapp/`, `scripts/`, `docs/`, `legacy_sheets/`).
- Initialized **Git version control** with a robust `.gitignore` to prevent tracking `.env` credentials, virtual environments, and large `.csv` data dumps.
- Ensured total separation between the Python backend cron scripts and the public-facing API layer.

## 2. Interactive Web Dashboard (`webapp/`)
- Built a modern, dark-themed, glassmorphism HTML/CSS/JS web dashboard relying on the PHP API (`?type=signals`).
- Implemented real-time KPI aggregations, multi-tab navigation (Active Signals, Near Miss, All Stocks) and dynamic sorting + filtering.
- Fully decoupled from the Google Sheets structure. 

## 3. Server Domain Isolation & CI/CD (`deploy.ps1`)
- Confirmed Hostinger physical separation: `lightcoral-horse-765668.hostingersite.com` public files live entirely separate from `edumodes.com` and `foodmatetrading.com`.
- Created `deploy.ps1` for 1-click local deployment. It maps Web files to the domain's `public_html/` and Python backend files to the secure `/home/u159571437/nse_pipeline/` directory via SCP.
- Configured **Passwordless SSH keys** for smooth, zero-click CI/CD deployment execution.

---

## Session: 2026-03-14

---

## 1. Database State

| Metric | Value |
|---|---|
| Server | `srv1127.hstgr.io` (SSH port: **65002**) |
| Home path | `/home/u159571437/nse_pipeline/` |
| PHP API path | `/home/u159571437/public_html/api/` |
| Domain | `lightcoral-horse-765668.hostingersite.com` |
| DB Name | `u159571437_smkdata` |
| DB User | `u159571437_smkdata` |

### Tables
| Table | Rows | Notes |
|---|---|---|
| `nse_bhav_data` | ~103k | 33 trading days: Jan 27 – Mar 13 2026 |
| `stock_master` | 193 | Nifty 500 stocks with free float |
| `stock_signals` | 5,949 | 31 dates × 193 stocks (new) |

---

## 2. Changes Made This Session

### New Files Created

| File | Purpose |
|---|---|
| `nse_backfill.py` | Backfill historical NSE data for any date range (`--from DDMMYYYY --to DDMMYYYY`) |
| `migrate_signals.py` | One-time migration — creates `stock_signals` table (already run on server) |
| `nse_signals.py` | Daily script — computes accumulation signals per stock, upserts to `stock_signals` |

### Modified Files

| File | Changes |
|---|---|
| `public_html_api/nse.php` | Added `?type=signals` and `?type=screener` endpoints |
| `NSEScript.gs` | Added `Signals` and `Screener` sheets + menu items (`🔍 Refresh Signals`, `🎯 Refresh Screener`) |

---

## 3. Data Backfill

- Backfilled **23 trading days** (Jan 27 – Feb 26 2026) using `nse_backfill.py`
- Combined with existing 10 days = **33 total trading days** in DB
- NSE archive URL confirmed working for historical dates:
  `https://archives.nseindia.com/products/content/sec_bhavdata_full_{DDMMYYYY}.csv`

---

## 4. Stock Signals Logic

### Formula (client-provided)
```
signal_active = 1  when:
  Avg_Delivery_5  / Avg_Delivery_30  >= 2.0   (delivery spike)
  AND
  Avg_Volume_5    / Avg_Volume_30    >= 1.5   (volume surge)
```

### Interpretation
When both conditions are true simultaneously, the stock shows signs of **institutional accumulation** — smart money absorbing the tradeable float. This acts as a pre-filter to narrow 193 stocks down to high-conviction candidates each day.

### Signal Table: `stock_signals`
| Column | Description |
|---|---|
| `symbol` | NSE ticker |
| `trade_date` | Date of signal |
| `avg_del_5` | 5-day rolling average of delivery qty |
| `avg_del_30` | 30-day rolling average of delivery qty |
| `avg_vol_5` | 5-day rolling average of total traded qty |
| `avg_vol_30` | 30-day rolling average of total traded qty |
| `del_ratio` | avg_del_5 / avg_del_30 |
| `vol_ratio` | avg_vol_5 / avg_vol_30 |
| `signal_active` | 1 if both thresholds met, else 0 |
| `days_available` | Running count of trading days of data |

### Current status (as of 2026-03-13)
- **64 out of 193 stocks** are signal_active today
- Backfilled signals for all 31 available dates

---

## 5. API Endpoints (all live)

| Endpoint | Description |
|---|---|
| `?type=result` | Last 5 days bhavcopy + free float metrics (all 193) |
| `?type=analysis` | 5-day rolling volume & rotation % (all 193) |
| `?type=delivery` | Last 5 days ranked by delivery % (all 193) |
| `?type=signals` | Latest signal status for all 193 stocks |
| `?type=screener` | Full analysis but **only signal_active = 1 stocks** |
| `?type=master` | Read stock_master for editing |
| `?type=dates` | Available trade dates in DB |

---

## 6. Google Sheets Tabs

| Tab | Data Source | Purpose |
|---|---|---|
| Dashboard | Analysis sheet | Charts + Top 25 signal table |
| RESULT | `?type=result` | Raw 5-day bhavcopy + rotation per day |
| Analysis | `?type=analysis` | 5-day aggregates for all 193 stocks |
| Delivery | `?type=delivery` | 5-day delivery ranking |
| **Signals** *(new)* | `?type=signals` | All 193 with del_ratio/vol_ratio, colour-coded |
| **Screener** *(new)* | `?type=screener` | Only signal-active stocks with rotation analysis |
| Master | `?type=master` | Edit free float → sync to DB |

---

## 7. Cron Jobs on Server

| Schedule | Command | Purpose |
|---|---|---|
| `30 13 * * 1-5` | `venv/bin/python nse_fetcher.py` | Daily bhavcopy fetch → DB |
| `35 13 * * 1-5` | `venv/bin/python nse_signals.py` | Daily signal computation → DB |

---

## 8. Pending / Next Steps

- [ ] **Change rolling window from 5 days to 30 days** (paused — needs 30 days of data, now available)
  - Files to update: `nse.php` (LIMIT 5→30, column aliases), `NSEScript.gs` (column name refs)
- [ ] Free float: semi-annual refresh aligned to NSE index rebalancing (Jan/Jul)
  - All 193 stocks confirmed as Nifty 500 constituents
- [ ] Consider adding signals cron job to hPanel if not already done

---

## 9. Key Commands Reference

```bash
# SSH into server
ssh -p 65002 u159571437@srv1127.hstgr.io

# Upload file to pipeline folder
scp -P 65002 <local_file> u159571437@srv1127.hstgr.io:/home/u159571437/nse_pipeline/

# Upload file to API folder
scp -P 65002 <local_file> u159571437@srv1127.hstgr.io:/home/u159571437/public_html/api/

# Backfill historical bhavcopy data
venv/bin/python nse_backfill.py --from 27012026 --to 26022026

# Backfill all signals (run after backfilling bhavcopy)
venv/bin/python nse_signals.py --backfill

# Daily run (cron does this automatically)
venv/bin/python nse_fetcher.py
venv/bin/python nse_signals.py
```
