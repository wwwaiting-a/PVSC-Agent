# 启动 PVSC-Agent：后台开服务，等待健康检查，然后打开浏览器
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$url = "http://127.0.0.1:8000"

function Test-PVSC {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "$url/api/health" -TimeoutSec 1
        return $r.StatusCode -eq 200
    } catch {
        return $false
    }
}

if (-not (Test-PVSC)) {
    Write-Host "[PVSC-Agent] starting ..." -ForegroundColor Cyan
    Start-Process -FilePath "cmd.exe" `
        -ArgumentList @("/c", "`"$root\start.cmd`"") `
        -WorkingDirectory $root | Out-Null

    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 1
        if (Test-PVSC) { break }
    }
}

if (Test-PVSC) {
    Write-Host "[PVSC-Agent] ready -> $url" -ForegroundColor Green
    Start-Process $url
} else {
    Write-Host "[PVSC-Agent] start failed; check the server console." -ForegroundColor Red
    Read-Host "Press Enter to close"
}
