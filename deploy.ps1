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
scp -P $SSH_PORT .\webapp\signals.html    "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/"
scp -P $SSH_PORT .\webapp\css\styles.css  "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/css/styles.css"
scp -P $SSH_PORT .\webapp\css\events.css  "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/css/events.css"
scp -P $SSH_PORT .\webapp\js\app.js       "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/js/app.js"
scp -P $SSH_PORT .\webapp\js\events.js       "${SSH_ADDRESS}:${REMOTE_WEB_ROOT}/js/events.js"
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
tar -czf backend.tar.gz backend
scp -P $SSH_PORT backend.tar.gz "${SSH_ADDRESS}:${REMOTE_BACKEND}/"
ssh -p $SSH_PORT $SSH_ADDRESS "cd ${REMOTE_BACKEND} && tar -xzf backend.tar.gz && rm backend.tar.gz"
Remove-Item backend.tar.gz
Write-Host "[OK] Backend deployed successfully." -ForegroundColor Green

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
