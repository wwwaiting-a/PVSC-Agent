# One-click start for PVSC-Agent.
# Usage: right-click -> Run with PowerShell, or  .\start.ps1
#
# Notes:
# - esbuild may fail to clean its temp files on Windows (Access denied).
#   Point TEMP/TMP into the repo so the sandbox can delete them.
# - This script only builds the frontend; the Agent Harness is not wired yet,
#   so the page will stay on "waiting for twin data".

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$env:TEMP = Join-Path $PSScriptRoot ".tmp"
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null

# Python deps: fastapi + scipy are required by the inherited LP.
python -c "import fastapi, scipy" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[1/3] Installing Python dependencies ..." -ForegroundColor Cyan
    python -m pip install -r backend\requirements.txt
} else {
    Write-Host "[1/3] Python dependencies OK" -ForegroundColor DarkGray
}

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "[2/3] Building frontend ..." -ForegroundColor Cyan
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
