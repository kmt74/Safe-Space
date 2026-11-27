param([string]$TestFilter = '')

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

$composeArgs = @(
    'compose',
    '-p', 'safespace-pg-races',
    '-f', 'deploy/compose/test.yml',
    '-f', 'deploy/compose/pg-races.yml'
)
$python = '.\.venv\Scripts\python.exe'
$logDirectory = Join-Path (Get-Location) 'logs/evaluation/pg-races'
$logPath = Join-Path $logDirectory "$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').txt"
$testExitCode = 1
$oldApiUrl = $env:SAFESPACE_TEST_API_URL
$oldPgDsn = $env:SAFESPACE_TEST_PG_DSN
$oldProject = $env:SAFESPACE_PG_RACE_PROJECT
$logWriter = $null

try {
    if (-not (Test-Path -LiteralPath $python)) {
        throw 'Python venv not found. Create .venv and install requirements first.'
    }

    & $python -c 'import psycopg'
    if ($LASTEXITCODE -ne 0) {
        throw 'The venv is missing psycopg; install the project requirements first.'
    }

    & docker @composeArgs down --volumes --remove-orphans
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not clear the isolated PostgreSQL race-test stack.'
    }

    & docker @composeArgs up --build --detach --wait --wait-timeout 180 `
        postgres redis ml ml-proxy init api
    if ($LASTEXITCODE -ne 0) {
        & docker @composeArgs logs --no-color postgres redis ml ml-proxy init api
        throw 'Could not start the isolated PostgreSQL race-test stack.'
    }

    $env:SAFESPACE_TEST_API_URL = 'http://127.0.0.1:18010'
    $env:SAFESPACE_TEST_PG_DSN = `
        'postgresql://safespace_test:pg-race-test-only@127.0.0.1:15439/safespace_pg_races'
    $env:SAFESPACE_PG_RACE_PROJECT = 'safespace-pg-races'

    [System.IO.Directory]::CreateDirectory($logDirectory) | Out-Null
    Write-Host "Race-test log: $logPath"
    [System.IO.File]::WriteAllText(
        $logPath,
        "PostgreSQL BE-03 race acceptance run: $(Get-Date -Format o)`r`n",
        [System.Text.UTF8Encoding]::new($false)
    )
    $logWriter = [System.IO.File]::AppendText($logPath)
    try {
        $pytestArgs = @('-m', 'pytest', '--confcutdir=tests/integration',
            'tests/integration/test_pg_races.py', '-m', 'integration', '-v', '-rA')
        if ($TestFilter) { $pytestArgs += @('-k', $TestFilter) }
        & $python @pytestArgs 2>&1 |
            ForEach-Object {
                $line = $_.ToString()
                [Console]::WriteLine($line)
                $logWriter.WriteLine($line)
            }
        $testExitCode = $LASTEXITCODE
    }
    finally {
        $logWriter.Dispose()
        $logWriter = $null
    }
    if ($testExitCode -ne 0) {
        & docker @composeArgs logs --no-color postgres redis ml ml-proxy init api
    }
}
finally {
    if ($null -ne $logWriter) {
        $logWriter.Dispose()
    }
    & docker @composeArgs down --volumes --remove-orphans
    if ($LASTEXITCODE -ne 0) {
        Write-Error 'Could not remove the isolated PostgreSQL race-test stack and volumes.'
        if ($testExitCode -eq 0) {
            $testExitCode = 1
        }
    }

    $env:SAFESPACE_TEST_API_URL = $oldApiUrl
    $env:SAFESPACE_TEST_PG_DSN = $oldPgDsn
    $env:SAFESPACE_PG_RACE_PROJECT = $oldProject
}

exit $testExitCode
