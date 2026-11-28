<#
.SYNOPSIS
  Open the API (port 8100) and the dashboard (port 5173) in two PowerShell windows.
  Stop each with Ctrl+C in its window.
#>
param([int]$ApiPort = 8100)
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$backend'; .\.venv\Scripts\python.exe -m app.serve --port $ApiPort --reload"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$frontend'; `$env:VITE_BACKEND_URL='http://127.0.0.1:$ApiPort'; npm run dev"

Write-Host "API:       http://127.0.0.1:$ApiPort/docs"
Write-Host "Dashboard: http://localhost:5173"
