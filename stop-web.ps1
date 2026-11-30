# 停止 PVSC-Agent：只停止 8000 端口上的 Python 服务
$ErrorActionPreference = "Stop"

$conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if (-not $conn) {
    Write-Host "[PVSC-Agent] not running (port 8000 is free)." -ForegroundColor DarkGray
    Start-Sleep -Seconds 2
    exit 0
}

$procId = $conn.OwningProcess
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue
if (-not $proc) {
    Write-Host "[PVSC-Agent] listener found, but process not readable." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

$cmdline = [string]$proc.CommandLine
if ($proc.Name -notmatch "^python" -or $cmdline -notmatch "run\.py|uvicorn|PVSC-Agent") {
    Write-Host "[PVSC-Agent] port 8000 is occupied by:" -ForegroundColor Red
    Write-Host "  $($proc.Name)  $cmdline"
    Write-Host "[PVSC-Agent] refuse to stop an unrelated process." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

Write-Host "[PVSC-Agent] stopping pid=$procId ..." -ForegroundColor Cyan
Stop-Process -Id $procId -Force
Start-Sleep -Seconds 2

if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "[PVSC-Agent] port 8000 is still listening." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

Write-Host "[PVSC-Agent] stopped. Port 8000 is free." -ForegroundColor Green
Start-Sleep -Seconds 1
