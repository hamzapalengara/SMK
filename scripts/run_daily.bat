@echo off
:: ============================================================
::  NSE Bhavcopy → PostgreSQL Daily Refresh
::  Schedule this via Windows Task Scheduler to run at 19:00 IST
::  (NSE typically publishes the file by ~18:30 IST)
:: ============================================================

:: ── Change this to your actual Python path if needed ──────
set PYTHON=python

:: ── Change this to the absolute path of nse_pipeline\ ─────
set SCRIPT_DIR=C:\Users\HP\Learning\SMK\nse_pipeline

:: ── Activate virtual environment if you use one ───────────
:: Uncomment and adjust path below if using a venv:
:: call "%SCRIPT_DIR%\venv\Scripts\activate.bat"

cd /d "%SCRIPT_DIR%"

echo [%DATE% %TIME%] Starting NSE fetch...
%PYTHON% nse_fetcher.py >> "%SCRIPT_DIR%\nse_fetcher.log" 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [%DATE% %TIME%] Completed successfully.
) else (
    echo [%DATE% %TIME%] FAILED with error code %ERRORLEVEL%. Check nse_fetcher.log.
)
