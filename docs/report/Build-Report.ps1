param(
    [string]$Tectonic = '',
    [string]$Python = ''
)
$ErrorActionPreference = 'Stop'
$reportRoot = $PSScriptRoot
$repoRoot = (Resolve-Path (Join-Path $reportRoot '../..')).Path
$outputRoot = Join-Path $repoRoot 'output/pdf'
$previewRoot = Join-Path $repoRoot '.cache/report-render'
New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
New-Item -ItemType Directory -Force -Path $previewRoot | Out-Null
if (-not $Tectonic) {
    $localTool = Join-Path $repoRoot '.cache/report-tools/tectonic.exe'
    $Tectonic = if (Test-Path -LiteralPath $localTool) { $localTool } else { 'tectonic' }
}
if (-not $Python) {
    $localPython = Join-Path $repoRoot '.cache/report-venv/Scripts/python.exe'
    $Python = if (Test-Path -LiteralPath $localPython) { $localPython } else { 'python' }
}
foreach ($document in @('report', 'experiments')) {
    & $Tectonic -X compile (Join-Path $reportRoot "$document.tex") --outdir $outputRoot --keep-logs
    if ($LASTEXITCODE -ne 0) { throw "LaTeX build failed: $document" }
    Move-Item -LiteralPath (Join-Path $outputRoot "$document.pdf") `
        -Destination (Join-Path $outputRoot "safespace-$document.pdf") -Force
    Move-Item -LiteralPath (Join-Path $outputRoot "$document.log") `
        -Destination (Join-Path $previewRoot "$document.log") -Force
}
& $Python -X utf8 (Join-Path $reportRoot 'validate_pdf.py')
if ($LASTEXITCODE -ne 0) { throw 'PDF validation failed; inspect the generated previews.' }
Write-Output "Built report and experiment plan in $outputRoot"
