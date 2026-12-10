<#
.SYNOPSIS
    Installs and starts the TURZX-Monitor Windows Scheduled Task (windowless, auto-starts at logon).
.PARAMETER Brightness
    Screen brightness percentage (0-100). Default: 65.
.PARAMETER Interval
    Refresh interval in seconds (>= 1). Default: 3.
.PARAMETER Reverse
    Rotate the display 180 degrees.
#>
param(
    [int]$Brightness = 65,
    [double]$Interval = 3,
    [switch]$Reverse
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $root 'turzx-monitor.py'

$pyw = Join-Path $root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $pyw)) {
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        $pyw = $cmd.Source
    } else {
        throw "Could not find .venv\Scripts\pythonw.exe or pythonw.exe on PATH. Create a venv first (see README.md)."
    }
}

$argList = @("`"$script`"", "--brightness", $Brightness, "--interval", $Interval)
if ($Reverse) { $argList += "--reverse" }
$arguments = $argList -join ' '

$action = New-ScheduledTaskAction -Execute $pyw -Argument $arguments -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
    -TaskName "TURZX-Monitor" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "TURZX 8.8-inch portrait hardware monitor" `
    -Force | Out-Null

Start-ScheduledTask -TaskName "TURZX-Monitor"
Write-Host "Installed and started Scheduled Task 'TURZX-Monitor'." -ForegroundColor Green
