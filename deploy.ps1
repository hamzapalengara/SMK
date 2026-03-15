<#
.SYNOPSIS
Deploys the SMK Screener project to the Hostinger server.

.DESCRIPTION
This script uses SCP (Secure Copy Protocol) to selectively upload the local
folders to their exact isolated destinations on the Hostinger server, ensuring
zero impact on other domains (like edumodes.com).

Usage:
  .\deploy.ps1
#>

$ErrorActionPreference = "Stop"

# ── server configuration ───────────────────────────────────────
$SSH_USER = "u159571437"
$SSH_HOST = "srv1127.hstgr.io"
$SSH_PORT = "65002"

# ── remote isolation paths ─────────────────────────────────────
# This explicitly targets ONLY the lightcoral domain folder, protecting your other apps
$REMOTE_WEB_ROOT  = "/home/u159571437/domains/lightcoral-horse-765668.hostingersite.com/public_html"
$REMOTE_BACKEND   = "/home/u159571437/nse_pipeline"

$SSH_ADDRESS = "${SSH_USER}@${SSH_HOST}"

Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "🚀 STARTING DEPLOYMENT TO HOSTINGER..." -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host ""

# 1. DEPLOY WEB APP (FRONTEND)
Write-Host "➔ Deploying WebApp (HTML/CSS/JS) to $REMOTE_WEB_ROOT..." -ForegroundColor Yellow
# We upload individual folders to avoid PowerShell '*' expansion bugs
scp -P $SSH_PORT .\webapp\index.html "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/"
scp -P $SSH_PORT -r .\webapp\css "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/"
scp -P $SSH_PORT -r .\webapp\js "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/"
Write-Host "✔ WebApp deployed successfully." -ForegroundColor Green
Write-Host ""

# 2. DEPLOY API (PHP)
Write-Host "➔ Deploying API (PHP endpoints) to ${REMOTE_WEB_ROOT}/api/..." -ForegroundColor Yellow
scp -P $SSH_PORT .\api\nse.php "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/api/"
scp -P $SSH_PORT .\api\update_master.php "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/api/"
# We use the isolated nse_pipeline directory for the highly secure db_config 
scp -P $SSH_PORT .\api\db_config.php "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
Write-Host "✔ API deployed successfully." -ForegroundColor Green
Write-Host ""

# 3. DEPLOY BACKEND (PYTHON)
Write-Host "➔ Deploying Backend (Python Cron Scripts) to $REMOTE_BACKEND..." -ForegroundColor Yellow
scp -P $SSH_PORT .\backend\nse_fetcher.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_signals.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\nse_backfill.py "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
scp -P $SSH_PORT .\backend\requirements.txt "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
# We intentionally DO NOT deploy .env here. Your server's .env stays untouched!
Write-Host "✔ Backend deployed successfully." -ForegroundColor Green
Write-Host ""

Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "🎉 DEPLOYMENT COMPLETE!" -ForegroundColor Green
Write-Host "Your website and background scripts have been updated safely." -ForegroundColor Cyan
Write-Host "=======================================================" -ForegroundColor Cyan
