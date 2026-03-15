# NSE Data Pipeline & Dashboard — Full Documentation

This document serves as the master reference for the automated NSE data pipeline. It explains how the system was built, how the different pieces connect, where they are hosted, and how to maintain or modify them in the future.

---

## Architecture Overview

The system consists of three main components:
1. **Data Fetcher (Python)**: Fetches the daily Bhavcopy from the NSE archives and inserts it into MySQL.
2. **Database & API (MySQL & PHP)**: Centralised storage for daily data and the static `stock_master` free float data. Exposes data to Google Sheets via JSON/CSV.
3. **Frontend Dashboard (Google Sheets + Apps Script)**: The user interface where data is visualised and the `stock_master` can be easily edited.

---

## 1. The Data Fetcher (Python)

### Location
- Hosted on the Hostinger server under `~/nse_pipeline/`
- Main script: `nse_fetcher.py`

### How it works
- The script dynamically checks the last 7 days (`max_lookback`) to automatically detect the latest trading day in the NSE archives.
- It uses `requests.get` with headers mimicking an ordinary web browser to download the NSE Equity Bhavcopy (`sec_bhavdata_full_DDMMYYYY.csv`).
- It cleans the dataframe (mapping columns, correcting empty records).
- It executes a bulk upsert (`INSERT ... ON DUPLICATE KEY UPDATE`) directly into the `nse_bhav_data` MySQL table.

### Scheduler (Cron Job)
- The fetcher runs automatically via a Linux Cron Job on Hostinger.
- **Schedule**: `0 19 * * 1-5`
- This translates to **Every Monday to Friday at 19:00 IST** (which allows the NSE enough time to publish the day's file between 18:00 and 18:30 IST).

### Executing Manually
If you need to fetch historical data manually, you can log in via SSH and run:
```bash
~/nse_pipeline/venv/bin/python ~/nse_pipeline/nse_fetcher.py --date DDMMYYYY
```

---

## 2. Database & API (MySQL & PHP)

### Database (`u159571437_smkdata`)
The database contains two crucial tables:
1. `nse_bhav_data`: The daily historical records appended by the Python fetcher.
2. `stock_master`: Contains the `free_float` logic isolated to exactly the 193 tracked stocks you care about.

### API Endpoints (`public_html/api/`)
The database is securely exposed to Google Sheets via custom PHP endpoints:
1. `nse.php?type=result`: Fetches the latest 5 days of data integrated with free float metadata (`rotation_pct`, etc).
2. `nse.php?type=analysis`: Executes a highly complex rolling 5-day volume calculation per stock.
3. `nse.php?type=delivery`: Filters and ranks the last 5 days of trading by `deliv_per` and `delivery_rotation_pct`.
4. `update_master.php`: Accepts secure POST requests to bulk-update `free_float` fields in the `stock_master` table.

> **Security Note:** The actual database credentials (`DB_HOST`, `DB_USER`, `DB_PASSWORD`) are purposely placed OUTSIDE the `public_html/` web directory in `~/nse_pipeline/db_config.php` so they cannot be exposed to the public.

---

## 3. Frontend Dashboard (Google Sheets)

### Setup
The frontend is built using **Google Apps Script** (`NSEScript.gs`).
- The script handles fetching from all of the PHP APIs (bypassing the need for manual CSV downloads).
- Data is directly injected into the `RESULT`, `Analysis`, and `Delivery` tabs.
- Auto-resize and basic styling are automatically applied.

### Daily Trigger
- Alongside the manual "Refresh" buttons within the custom `📊 NSE Data` menu, the Apps Script contains a daily time-based trigger.
- **Trigger**: Runs automatically every day around **19:30 IST**. This creates a perfect sequence:
  1. *19:00 IST*: Python pulls from NSE -> MySQL.
  2. *19:30 IST*: Google Sheets pulls from MySQL -> Dashboard.

### Editing Free Float
- When a user chooses "Load / Reload Master" from the custom menu, the API fetches `stock_master` into a spreadsheet.
- A user modifies the yellow column and hits "Sync Master → Database".
- The App Script packages the new values into JSON and `POST`s it to `update_master.php`, securely applying them in MySQL.

---

## 4. How to Handle Future Changes

### 1. Adding a new stock to the Watchlist
You just need to add it to the MySQL database.
- Go into Google Sheets -> Load Master.
- Add a new row to the bottom with the `SYMBOL` and `FREE_FLOAT`.
- Click "Sync Master".
- Future runs will now map this stock and generate analysis for it!

### 2. Changing the Rolling 5-Day window to 10-Days
If you later decide you want 10 days of analysis instead of 5:
- Edit the `public_html/api/nse.php` script.
- Locate the `analysis` queries and update `LIMIT 5` to `LIMIT 10`.
- Append new `d5_vol` through `d9_vol` columns dynamically.

### 3. Debugging failing fetches
If data stops flowing:
- SSH into the server and check the Python fetcher logs: `tail -n 100 ~/nse_pipeline/nse_fetcher.log`
- If you notice unexpected behavior on the web APIs, turn `display_errors(1)` on temporarily within `nse.php`.

### 4. Moving Servers or Domains
If you ever migrate Hostinger accounts:
1. Export the MySQL database via phpMyAdmin.
2. Re-upload your `nse_pipeline` folder to the new server home directory.
3. Edit `db_config.php` with the new server's SQL credentials.
4. Update the URLs in `NSEScript.gs` in Google Sheets to point to the new domain.
