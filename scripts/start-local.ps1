param(
    [switch]$Detach,
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if ($Stop) {
    if (Test-Path '.venv\Scripts\python.exe') {
        & '.venv\Scripts\python.exe' scripts/local.py --stop
    }
    exit $LASTEXITCODE
}
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv; if ($LASTEXITCODE -ne 0) { throw 'Failed to create Python venv.' } }
& '.venv\Scripts\python.exe' -m pip install --disable-pip-version-check -q -r requirements/windows.lock
if ($LASTEXITCODE -ne 0) { throw 'Failed to install Python dependencies.' }
if (-not (Test-Path 'frontend\node_modules\.bin\vite.cmd')) {
    Push-Location frontend
    try { npm.cmd ci; if ($LASTEXITCODE -ne 0) { throw 'Failed to install frontend dependencies.' } } finally { Pop-Location }
}
if ($Detach) {
    & '.venv\Scripts\python.exe' scripts/local.py --detach
} else {
    & '.venv\Scripts\python.exe' scripts/local.py
}
