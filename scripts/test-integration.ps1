$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

$composeArgs = @('compose', '-f', 'deploy/compose/test.yml')
$python = '.\.venv\Scripts\python.exe'
$testExitCode = 1

try {
    if (-not (Test-Path -LiteralPath $python)) {
        throw 'Python venv not found. Create .venv and install requirements first.'
    }

    & docker @composeArgs down --volumes --remove-orphans
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not clear the isolated integration-test stack.'
    }

    & docker @composeArgs up --build --detach --wait --wait-timeout 120
    if ($LASTEXITCODE -ne 0) {
        & docker @composeArgs logs --no-color api ml dispatcher worker llm-mock init
        throw 'Could not start the integration-test stack.'
    }

    & $python -m pytest --confcutdir=tests/integration tests/integration `
        -m integration --ignore=tests/integration/test_pg_races.py -v
    $testExitCode = $LASTEXITCODE
    if ($testExitCode -ne 0) {
        & docker @composeArgs logs --no-color api ml dispatcher worker llm-mock init
    }
}
finally {
    & docker @composeArgs down --volumes --remove-orphans
    if ($LASTEXITCODE -ne 0) {
        Write-Error 'Could not remove the isolated integration-test stack and its volumes.'
        if ($testExitCode -eq 0) {
            $testExitCode = 1
        }
    }
}

exit $testExitCode
