# NSE Bhavcopy → MySQL Pipeline (Server Deployment)

Fetches the NSE Equity Bhavcopy CSV for the latest trading day and
upserts it into the Hostinger MySQL database — all running **server-side**,
scheduled via Hostinger's built-in Cron Jobs.

---

## Project Structure

```
nse_pipeline/
├── .env                ← your DB credentials (stays on server, never shared)
├── .env.example        ← template to reference
├── requirements.txt    ← Python dependencies
├── setup_db.py         ← one-time: creates the MySQL table
├── nse_fetcher.py      ← main daily script
├── server_setup.sh     ← one-time: SSH setup script
└── nse_fetcher.log     ← auto-created log (appended each run)
```

---

## Step 1 — Upload Files to Hostinger

### Option A — Hostinger File Manager (easiest, no tools needed)
1. Log in → **hPanel → Files → File Manager**
2. Navigate to your home directory (e.g. `/home/u159571437/`)
3. Create a new folder called **`nse_pipeline`**
4. Upload all files from your local `nse_pipeline\` folder into it:
   - `nse_fetcher.py`
   - `setup_db.py`
   - `requirements.txt`
   - `.env`
   - `server_setup.sh`

### Option B — SFTP (e.g. FileZilla)
- **Host**: `srv1127.hstgr.io`
- **Username**: `u159571437`
- **Password**: your Hostinger account password
- **Port**: `22`
- Upload the whole `nse_pipeline/` folder to `/home/u159571437/`

---

## Step 2 — SSH into the Server and Run Setup

Hostinger provides SSH access. Enable it first if not done:
**hPanel → Advanced → SSH Access → Enable**

Then open a terminal on your PC:

```bash
ssh u159571437@srv1127.hstgr.io
```

Once connected:

```bash
cd ~/nse_pipeline
chmod +x server_setup.sh
bash server_setup.sh
```

This will:
- ✅ Create a Python virtual environment (`venv/`)
- ✅ Install all dependencies
- ✅ Create the `nse_bhav_data` MySQL table
- ✅ Run a dry-run to confirm everything works
- ✅ Print the exact cron command to copy

---

## Step 3 — Schedule with Hostinger Cron Jobs

1. Go to **hPanel → Advanced → Cron Jobs**
2. Click **Create new cron job**
3. Fill in:

| Field | Value |
|-------|-------|
| **Command** | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/nse_fetcher.py` |
| **Frequency** | Custom |
| **Minute** | `30` |
| **Hour** | `13` |
| **Day** | `*` |
| **Month** | `*` |
| **Weekday** | `1-5` (Mon–Fri only) |

> `30 13 * * 1-5` = every weekday at **13:30 UTC = 19:00 IST**  
> NSE typically publishes the bhavcopy by ~18:30 IST, so 19:00 IST is safe.

4. Click **Create**

---

## Database Table Schema

| Column | Type | Notes |
|--------|------|-------|
| `symbol` | VARCHAR(50) | NSE ticker |
| `series` | VARCHAR(10) | EQ, BE, GS, etc. |
| `trade_date` | DATE | Composite unique key with symbol+series |
| `prev_close` | DECIMAL(14,4) | |
| `open_price` | DECIMAL(14,4) | |
| `high_price` | DECIMAL(14,4) | |
| `low_price` | DECIMAL(14,4) | |
| `last_price` | DECIMAL(14,4) | |
| `close_price` | DECIMAL(14,4) | |
| `avg_price` | DECIMAL(14,4) | |
| `ttl_trd_qty` | BIGINT | Total traded quantity |
| `turnover_lacs` | DECIMAL(18,4) | Turnover in ₹ Lacs |
| `no_of_trades` | BIGINT | |
| `deliv_qty` | BIGINT | Delivery quantity |
| `deliv_per` | DECIMAL(8,4) | Delivery % |
| `inserted_at` | DATETIME | Auto-updated on upsert |

**Unique Key**: `(symbol, series, trade_date)` — re-running is always safe.

---

## Useful Queries (via phpMyAdmin or any MySQL client)

```sql
-- Latest day's data, top stocks by delivery %
SELECT symbol, trade_date, close_price, deliv_per, turnover_lacs
FROM nse_bhav_data
WHERE series = 'EQ'
  AND trade_date = (SELECT MAX(trade_date) FROM nse_bhav_data)
ORDER BY deliv_per DESC
LIMIT 20;

-- 5-day history for a specific stock
SELECT trade_date, close_price, ttl_trd_qty, deliv_per
FROM nse_bhav_data
WHERE symbol = 'RELIANCE' AND series = 'EQ'
ORDER BY trade_date DESC
LIMIT 5;

-- Check how many days of data you have
SELECT trade_date, COUNT(*) AS symbols
FROM nse_bhav_data
GROUP BY trade_date
ORDER BY trade_date DESC;
```

---

## Logs

Each run appends to `/home/u159571437/nse_pipeline/nse_fetcher.log`.

View the last 50 lines via SSH:
```bash
tail -50 ~/nse_pipeline/nse_fetcher.log
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `ModuleNotFoundError` | Make sure the cron command uses the **venv** python path, not system python |
| `Access denied for user` | Verify DB_USER and DB_PASSWORD in `.env` |
| `404` errors in log | NSE file for that day doesn't exist (holiday/weekend) — script handles this gracefully |
| Cron not running | Check hPanel Cron Jobs → ensure it's enabled; test by running the command directly in SSH |
| `nse_fetcher.log` not created | Check file permissions: `chmod 755 ~/nse_pipeline` |
