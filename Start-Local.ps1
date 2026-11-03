$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv; if ($LASTEXITCODE -ne 0) { throw 'Failed to create Python venv.' } }
& '.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Failed to install Python dependencies.' }
if (-not (Test-Path 'frontend\node_modules\.bin\vite.cmd')) {
    Push-Location frontend
    try { npm.cmd ci; if ($LASTEXITCODE -ne 0) { throw 'Failed to install frontend dependencies.' } } finally { Pop-Location }
}
& '.venv\Scripts\python.exe' scripts/local.py
