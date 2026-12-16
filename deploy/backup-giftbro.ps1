# Makes an encrypted backup of the accounts database, removes expired ones, and checks that they decrypt.
# Run by hand:  .\deploy\backup-giftbro.ps1
# Run every day (Windows Task Scheduler, once, in PowerShell):
#   schtasks /Create /SC DAILY /ST 21:00 /TN "GiftBro backup" /TR "powershell -NoProfile -ExecutionPolicy Bypass -File `"$PWD\deploy\backup-giftbro.ps1`""
# Then copy the files from GIFTBRO_BACKUP_DIR to a USB drive or cloud folder now and then, and keep GIFTBRO_BACKUP_KEY somewhere
# that is NOT this computer (a password manager). Without that key the backups cannot be opened.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $PSScriptRoot "api.production.env"
if (-not (Test-Path $envFile)) { throw "deploy\api.production.env not found." }

Get-Content $envFile | ForEach-Object {
  if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
    [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim(), "Process")
  }
}

Set-Location $root
$python = Join-Path $root "venv\Scripts\python.exe"
& $python -m accounts.backups create
& $python -m accounts.backups cleanup
& $python -m accounts.backups verify
if ($LASTEXITCODE -ne 0) { throw "Backup check failed." }
