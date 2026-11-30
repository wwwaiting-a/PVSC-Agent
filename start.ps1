# One-click start for PVSC-Agent.
# Usage: right-click -> Run with PowerShell, or  .\start.ps1
#
# What it does:
# 1. checks Python dependencies;
# 2. builds frontend/dist if it does not exist;
# 3. starts the FastAPI backend on http://127.0.0.1:8000.
#
# First run may take 1-3 minutes because npm install + Vite build run once.
# Press Ctrl+C in this window to stop the backend.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$env:TEMP = Join-Path $PSScriptRoot ".tmp"
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null

# Python deps: FastAPI + SciPy are required by the backend and LP.
python -c "import fastapi, scipy" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[1/3] Installing Python dependencies ..." -ForegroundColor Cyan
    python -m pip install -r backend\requirements.txt
} else {
    Write-Host "[1/3] Python dependencies OK" -ForegroundColor DarkGray
}

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "[2/3] Building frontend ..." -ForegroundColor Cyan
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Write-Host "npm not found. Install Node.js 18+ first." -ForegroundColor Red
        exit 1
    }
    Push-Location frontend
    npm install --no-audit --no-fund
    npm run build
    Pop-Location
} else {
    Write-Host "[2/3] Frontend already built, skipping" -ForegroundColor DarkGray
}

Write-Host "[3/3] Starting backend -> http://127.0.0.1:8000" -ForegroundColor Cyan
Set-Location backend
python run.py
