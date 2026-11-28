<#
.SYNOPSIS
  One-time local setup on Windows: database, backend venv, .env, migrations, demo data, frontend.

.DESCRIPTION
  Uses your existing PostgreSQL install. psql will ask for the *postgres* superuser password
  once (to create the app role and databases). pgvector is optional: without it the app uses
  an exact-search fallback automatically.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1
#>
param(
  [string]$PgBin = "C:\Program Files\PostgreSQL\18\bin",
  [string]$PgHost = "localhost",
  [int]$PgPort = 5432,
  [string]$DbUser = "supportops"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

function New-Secret([int]$bytes = 32) {
  $buffer = New-Object byte[] $bytes
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
  return ([Convert]::ToBase64String($buffer) -replace '[+/=]', '')
}

Write-Host "1/5 Creating role and databases (enter the postgres superuser password when asked)" -ForegroundColor Cyan
$envFile = Join-Path $backend ".env"
if (Test-Path $envFile) {
  Write-Host "    backend\.env already exists: skipping database creation." -ForegroundColor Yellow
} else {
  $dbPassword = New-Secret 18
  $sql = @"
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$DbUser') THEN
    CREATE ROLE $DbUser LOGIN PASSWORD '$dbPassword';
  ELSE
    ALTER ROLE $DbUser WITH LOGIN PASSWORD '$dbPassword';
  END IF;
END `$`$;
"@
  & "$PgBin\psql.exe" -h $PgHost -p $PgPort -U postgres -d postgres -v ON_ERROR_STOP=1 -c $sql
  # psql failures don't stop PowerShell, so check explicitly: writing .env after a failed step
  # would make the next run skip database creation.
  if ($LASTEXITCODE -ne 0) { throw "Could not set up the '$DbUser' role (wrong postgres password?). Nothing was written; run the script again." }
  foreach ($db in @("supportops", "supportops_test")) {
    $exists = & "$PgBin\psql.exe" -h $PgHost -p $PgPort -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'"
    if ($exists -ne "1") {
      & "$PgBin\psql.exe" -h $PgHost -p $PgPort -U postgres -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db OWNER $DbUser"
      if ($LASTEXITCODE -ne 0) { throw "Could not create database '$db'. Nothing was written; run the script again." }
    }
  }

  Write-Host "2/5 Writing backend\.env" -ForegroundColor Cyan
  $content = Get-Content (Join-Path $backend ".env.example") -Raw
  $content = $content -replace "supportops:CHANGE_ME@localhost:5432", "${DbUser}:${dbPassword}@${PgHost}:${PgPort}"
  $content = $content -replace "JWT_SECRET=CHANGE_ME_to_a_long_random_string", "JWT_SECRET=$(New-Secret 48)"
  Set-Content -Path $envFile -Value $content -Encoding utf8
}

Write-Host "3/5 Backend virtualenv and dependencies" -ForegroundColor Cyan
Push-Location $backend
try {
  if (-not (Test-Path ".venv")) { python -m venv .venv }
  & .\.venv\Scripts\python.exe -m pip install --upgrade pip -q
  & .\.venv\Scripts\python.exe -m pip install -e ".[dev]" -q
  if ($LASTEXITCODE -ne 0) { throw "Installing backend dependencies failed (see the pip output above)." }

  Write-Host "4/5 Migrations and demo data" -ForegroundColor Cyan
  & .\.venv\Scripts\python.exe -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { throw "Database migrations failed (see the error above)." }
  & .\.venv\Scripts\python.exe -m app.seed
  if ($LASTEXITCODE -ne 0) { throw "Loading demo data failed (see the error above)." }
} finally {
  Pop-Location
}

Write-Host "5/5 Frontend dependencies" -ForegroundColor Cyan
Push-Location $frontend
try { npm install } finally { Pop-Location }

Write-Host ""
Write-Host "Done. Start both servers with: .\scripts\dev.ps1" -ForegroundColor Green
Write-Host "Dashboard: http://localhost:5173  (login rooh.owner@example.com / demo12345)"
