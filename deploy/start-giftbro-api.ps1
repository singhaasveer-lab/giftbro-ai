# Starts the GiftBro API on this computer and opens a free Cloudflare quick tunnel to it.
# Run from PowerShell:  .\deploy\start-giftbro-api.ps1     (Ctrl+C stops both)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $PSScriptRoot "api.production.env"

if (-not (Test-Path $envFile)) { throw "Create deploy\api.production.env from deploy\api.production.env.example first." }
if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) { throw "cloudflared not found. Install it with: winget install --id Cloudflare.cloudflared" }

Get-Content $envFile | ForEach-Object {
  if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
    [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim(), "Process")
  }
}

Set-Location $root
$python = Join-Path $root "venv\Scripts\python.exe"
# One worker only: rate limits and chats live in this process's memory.
$api = Start-Process -PassThru -NoNewWindow -FilePath $python -ArgumentList "-m", "uvicorn", "api:app", "--host", "127.0.0.1", "--port", "8000", "--workers", "1"
try {
  Start-Sleep -Seconds 4
  Write-Host ""
  Write-Host "Look for the https://....trycloudflare.com address below. Put it in Cloudflare as GIFTBRO_API_URL." -ForegroundColor Cyan
  cloudflared tunnel --url http://127.0.0.1:8000
}
finally {
  if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id -Force }
}
