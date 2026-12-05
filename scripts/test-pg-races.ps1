param([string]$TestFilter = '')

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create .venv and install requirements first.' }
$runnerArgs = @('scripts/test_stack.py', '--postgres')
if ($TestFilter) { $runnerArgs += @('--filter', $TestFilter) }
& $python @runnerArgs
exit $LASTEXITCODE
