<#
Install or update MaarBot on a Windows box and run it as the SYSTEM task MaarBot.

Run on the box, as Administrator, from the repo clone (for example C:\MaarBot):

    powershell -NoProfile -ExecutionPolicy Bypass -File deploy\install-task.ps1
    powershell -NoProfile -ExecutionPolicy Bypass -File deploy\install-task.ps1 -Restart   # after a git pull

.env and config.yaml must sit in the repo root first. They hold the Discord token, the API key and
the server's Discord IDs, so they are copied by hand and never committed.

The task starts at boot and has a second trigger every minute with IgnoreNew, so a bot that exits
or crashes is started again within a minute (the same pattern as MaarAdminAgent). The bot's own log
is logs\bot.log, rotated by the bot at 2 MB x 3.
#>
param(
    [string]$Python = 'C:\Program Files\Python312\python.exe',
    [string]$TaskName = 'MaarBot',
    [switch]$Restart,
    [switch]$NoStart
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

foreach ($f in '.env', 'config.yaml') {
    if (-not (Test-Path -LiteralPath (Join-Path $Root $f))) {
        throw "missing $f in $Root (copy it by hand; it is not in git)"
    }
}

$Venv = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Venv)) {
    Write-Host "creating .venv with $Python"
    & $Python -m venv (Join-Path $Root '.venv')
    if ($LASTEXITCODE) { throw 'venv failed' }
}
Write-Host 'installing requirements'
& $Venv -m pip install -q --disable-pip-version-check -r (Join-Path $Root 'requirements.txt')
if ($LASTEXITCODE) { throw 'pip install failed' }

function Stop-MaarBotProcess {
    # The venv python.exe is a launcher: the bot itself runs in a child under the base Python.
    # Collect both before stopping the task, or the child is orphaned and a second bot starts.
    $all = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'")
    $launchers = @($all | Where-Object { $_.ExecutablePath -eq $Venv -and $_.CommandLine -match '-m bot' })
    $ids = @($launchers | ForEach-Object { $_.ProcessId })
    $ids += @($all | Where-Object { $ids -contains $_.ParentProcessId } | ForEach-Object { $_.ProcessId })
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    foreach ($id in $ids) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    if ($ids) { Write-Host "stopped bot processes: $($ids -join ', ')" }
}

$action = New-ScheduledTaskAction -Execute $Venv -Argument '-X utf8 -u -m bot' -WorkingDirectory $Root
$boot = New-ScheduledTaskTrigger -AtStartup
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest

if ($Restart) { Stop-MaarBotProcess }
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $boot, $every -Settings $settings `
    -Principal $principal -Description 'MaarBot Discord bot (github.com/sulorsermaar-tech/MaarBot)' -Force | Out-Null
Write-Host "task $TaskName registered: $Venv -X utf8 -u -m bot in $Root"

if (-not $NoStart) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "task $TaskName started; watch $Root\logs\bot.log"
}
