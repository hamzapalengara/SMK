<#
.SYNOPSIS
Deploys the SMK Screener project to the Hostinger server.

.DESCRIPTION
This script uses SCP (Secure Copy Protocol) to selectively upload the local
folders to their exact isolated destinations on the Hostinger server, ensuring
zero impact on other domains.

Usage:
  .\deploy.ps1
#>

$ErrorActionPreference = "Stop"

# -- always run relative to the script's own directory ----------
Set-Location $PSScriptRoot

# -- server configuration ---------------------------------------
$SSH_USER = "u159571437"
$SSH_HOST = "srv1127.hstgr.io"
$SSH_PORT = "65002"

# -- remote isolation paths -------------------------------------
$REMOTE_WEB_ROOT  = "/home/u159571437/domains/lightcoral-horse-765668.hostingersite.com/public_html"
$REMOTE_BACKEND   = "/home/u159571437/nse_pipeline"

$SSH_ADDRESS = "${SSH_USER}@${SSH_HOST}"

Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "[START] STARTING DEPLOYMENT TO HOSTINGER..." -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host ""

# 1. DEPLOY WEB APP (FRONTEND)
Write-Host "-> Deploying WebApp to $REMOTE_WEB_ROOT..." -ForegroundColor Yellow
scp -P $SSH_PORT .\webapp\index.html    "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/"
scp -P $SSH_PORT .\webapp\css\styles.css  "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/css/styles.css"
scp -P $SSH_PORT .\webapp\js\app.js       "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/js/app.js"
scp -P $SSH_PORT .\webapp\partials\sidebar.html   "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/partials/sidebar.html"
scp -P $SSH_PORT .\webapp\partials\header.html    "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/partials/header.html"
scp -P $SSH_PORT .\webapp\partials\dashboard.html "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/partials/dashboard.html"
scp -P $SSH_PORT .\webapp\partials\table.html     "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/partials/table.html"
Write-Host "[OK] WebApp deployed successfully." -ForegroundColor Green
Write-Host ""

# 2. DEPLOY API (PHP)
Write-Host "-> Deploying API (PHP endpoints) to ${REMOTE_WEB_ROOT}/api/..." -ForegroundColor Yellow
scp -P $SSH_PORT .\api\nse.php "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/api/"
scp -P $SSH_PORT .\api\update_master.php "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/api/"
scp -P $SSH_PORT .\api\db_config.php "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
Write-Host "[OK] API deployed successfully." -ForegroundColor Green
Write-Host ""

# 3. DEPLOY BACKEND (PYTHON)
Write-Host "-> Deploying Backend (Python Cron Scripts) to $REMOTE_BACKEND..." -ForegroundColor Yellow
ssh -p $SSH_PORT $SSH_ADDRESS "mkdir -p ${REMOTE_BACKEND}/core ${REMOTE_BACKEND}/signals ${REMOTE_BACKEND}/strategies ${REMOTE_BACKEND}/base/daily ${REMOTE_BACKEND}/base/intraday ${REMOTE_BACKEND}/base/reference ${REMOTE_BACKEND}/base/quality ${REMOTE_BACKEND}/base/events ${REMOTE_BACKEND}/derived/swing ${REMOTE_BACKEND}/derived/intraday ${REMOTE_BACKEND}/derived/news ${REMOTE_BACKEND}/diagnostics"
scp -P $SSH_PORT .\backend\_compat.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_signals.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_backfill.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_index_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\market_index_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\trading_calendar_updater.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\run_quality_checks.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\scheduler_runner.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\scheduler_jobs.json "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\corporate_announcements_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\stock_news_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\event_ai_enricher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_intraday_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_intraday_signals.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_swing_intraday.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_news_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT -r .\backend\core\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/core/"
scp -P $SSH_PORT -r .\backend\signals\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/signals/"
scp -P $SSH_PORT -r .\backend\strategies\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/strategies/"
scp -P $SSH_PORT -r .\backend\base\daily\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/base/daily/"
scp -P $SSH_PORT -r .\backend\base\intraday\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/base/intraday/"
scp -P $SSH_PORT -r .\backend\base\reference\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/base/reference/"
scp -P $SSH_PORT -r .\backend\base\quality\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/base/quality/"
scp -P $SSH_PORT -r .\backend\base\events\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/base/events/"
scp -P $SSH_PORT -r .\backend\derived\swing\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/derived/swing/"
scp -P $SSH_PORT -r .\backend\derived\intraday\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/derived/intraday/"
scp -P $SSH_PORT -r .\backend\derived\news\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/derived/news/"
scp -P $SSH_PORT -r .\backend\diagnostics\* "${SSH_ADDRESS}:${REMOTE_BACKEND}/diagnostics/"
scp -P $SSH_PORT .\backend\requirements.txt "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\run_intraday_if_market.sh "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\run_daily_base_refresh.sh "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\run_scheduler.sh "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
Write-Host "[OK] Backend deployed successfully." -ForegroundColor Green
Write-Host ""

# 4. FIX PERMISSIONS (HOSTINGER SCP QUIRK)
Write-Host "-> Fixing Directory Permissions (chmod 755)..." -ForegroundColor Yellow
ssh -p $SSH_PORT $SSH_ADDRESS "chmod 755 ${REMOTE_WEB_ROOT}/css && chmod 755 ${REMOTE_WEB_ROOT}/js && chmod 755 ${REMOTE_WEB_ROOT}/partials"
ssh -p $SSH_PORT $SSH_ADDRESS "chmod +x ${REMOTE_BACKEND}/run_intraday_if_market.sh ${REMOTE_BACKEND}/run_daily_base_refresh.sh ${REMOTE_BACKEND}/run_scheduler.sh"
Write-Host "[OK] Permissions fixed." -ForegroundColor Green
Write-Host ""

Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "[DONE] DEPLOYMENT COMPLETE!" -ForegroundColor Green
Write-Host "Your website and background scripts have been updated safely." -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Cyan
