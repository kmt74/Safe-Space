[CmdletBinding()]
param(
    [switch]$Install,
    [string]$IdentityFile = 'D:\SafeSpace-Secrets\backup-age-identity.txt',
    [string]$BackupDir = 'D:\SafeSpace-Backups\staging'
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $repo '.venv\Scripts\python.exe'
$remote = 'safespace-backups:SafeSpace-Database-Backups/personal'
$taskName = 'SafeSpace Personal PostgreSQL Backup'

function Assert-BackupFiles {
    foreach ($path in @($IdentityFile, $python)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "Required file missing: $path"
        }
    }
}

if ($Install) {
    Assert-BackupFiles
    $zone = Get-TimeZone
    if ($zone.BaseUtcOffset -ne [TimeSpan]::FromHours(7) -or $zone.SupportsDaylightSavingTime) {
        throw 'Set Windows to a fixed UTC+07:00 timezone before registering the noon backup.'
    }
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        throw "Scheduled task already exists: $taskName"
    }
    $arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "{0}" -IdentityFile "{1}" -BackupDir "{2}"' -f `
        $PSCommandPath, $IdentityFile, $BackupDir
    $powershell = Join-Path $PSHOME 'powershell.exe'
    if (-not (Test-Path -LiteralPath $powershell -PathType Leaf)) {
        $powershell = Join-Path $PSHOME 'pwsh.exe'
    }
    $action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $repo
    $trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours(12))
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal
    return
}

$transcriptStarted = $false
$locationPushed = $false
try {
    Assert-BackupFiles
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
    Start-Transcript -LiteralPath (Join-Path $BackupDir 'personal-backup-last-run.log') | Out-Null
    $transcriptStarted = $true

    # Task Scheduler may start with a stale PATH even if these tools were installed with WinGet.
    foreach ($tool in @(@{ Name = 'rclone'; Package = 'Rclone.Rclone*' }, @{ Name = 'age'; Package = 'FiloSottile.age*' })) {
        if (-not (Get-Command $tool.Name -CommandType Application -ErrorAction SilentlyContinue)) {
            $packages = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
            $exe = Get-ChildItem -Path (Join-Path $packages $tool.Package) -Recurse `
                -Filter ($tool.Name + '.exe') -File -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $exe) { throw "Tool missing: $($tool.Name)" }
            $env:Path = "$($exe.DirectoryName);$env:Path"
        }
    }

    $env:AGE_IDENTITY_FILE = (Resolve-Path -LiteralPath $IdentityFile).Path
    $env:AGE_RECIPIENT = & age-keygen -y $env:AGE_IDENTITY_FILE
    if ($LASTEXITCODE -ne 0 -or $env:AGE_RECIPIENT -notmatch '^age1[a-z0-9]+$') {
        throw 'Could not derive the age public recipient.'
    }

    Push-Location $repo
    $locationPushed = $true
    $backupArgs = @(
        'scripts/backup_postgres.py',
        '--compose-file', 'deploy/compose/production.yml',
        '--compose-file', 'deploy/compose/ml.yml',
        '--compose-file', 'deploy/compose/demo.yml',
        '--compose-file', 'deploy/compose/vercel.yml',
        '--env-file', '.env.demo-personal',
        '--project', 'safespace-personal',
        '--output-dir', $BackupDir,
        '--remote', $remote
    )
    & $python @backupArgs
    $backupExit = $LASTEXITCODE
    if ($backupExit -ne 0) { throw "Encrypted backup failed (exit $backupExit)." }
    & $python scripts/db_ops_check.py --api-url 'http://127.0.0.1:18081' `
        --backup-dir $BackupDir --backup-remote $remote --require-remote --max-backup-age-hours 24
    if ($LASTEXITCODE -ne 0) { throw "Post-backup operations check failed (exit $LASTEXITCODE)." }
    exit 0
}
finally {
    if ($locationPushed) { Pop-Location }
    if ($transcriptStarted) { Stop-Transcript | Out-Null }
}
