<#
.SYNOPSIS
  Start FS Market Intelligence on Windows.

.DESCRIPTION
  Builds the web app if it has not been built, optionally loads the demo universe, then starts the server.
  Settings come from environment variables and an optional .env file in the repository root (see README.md).

.PARAMETER Demo
  Create the database if needed and load the 19-instrument demo universe. Uses generated FIXTURE data only,
  so it needs no API key. Safe to repeat.

.PARAMETER Port
  Port to listen on (default 8000).

.PARAMETER Bind
  Address to listen on. Default 127.0.0.1 (this computer only). The app has NO sign-in: only bind to a
  network address behind something that authenticates people (see README, "Security").

.PARAMETER Rebuild
  Rebuild the web app even if a build exists.

.EXAMPLE
  .\scripts\start.ps1 -Demo
#>
[CmdletBinding()]
param(
  [switch]$Demo,
  [int]$Port = 8000,
  [string]$Bind = "127.0.0.1",
  [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
  throw "Python environment not found at .venv. Follow 'Quick start' in README.md (python -m venv .venv, then pip install -e .[talib])."
}

$Index = Join-Path $Root "apps\web\dist\index.html"
if ($Rebuild -or -not (Test-Path $Index)) {
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js (npm) is needed once, to build the web app. Install Node 22 LTS." }
  Write-Host "Building the web app..." -ForegroundColor Cyan
  Push-Location (Join-Path $Root "apps\web")
  try {
    if (-not (Test-Path "node_modules")) { npm ci --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw "npm ci failed" } }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "web build failed" }
  } finally { Pop-Location }
}

if ($Demo) {
  Write-Host "Preparing the demo database (generated sample data, not market data)..." -ForegroundColor Cyan
  & $Py scripts\init_db.py --seed-universe
  if ($LASTEXITCODE -ne 0) { throw "could not prepare the demo database" }
}

if ($Bind -notin @("127.0.0.1", "localhost", "::1")) {
  Write-Warning "Listening on $Bind. This app has no sign-in: anyone who can reach this address can use it. Put it behind authentication."
}

Write-Host "FS Market Intelligence: http://${Bind}:${Port}   (Ctrl+C to stop)" -ForegroundColor Green
& $Py -m uvicorn --factory app.main:asgi --app-dir apps/api --host $Bind --port $Port
exit $LASTEXITCODE
