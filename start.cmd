@echo off
rem One-click wrapper: bypasses PowerShell execution policy for this script only.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
pause
