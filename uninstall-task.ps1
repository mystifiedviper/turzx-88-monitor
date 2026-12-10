<#
.SYNOPSIS
    Stops and removes the TURZX-Monitor Windows Scheduled Task.
#>
$ErrorActionPreference = 'SilentlyContinue'

Stop-ScheduledTask -TaskName "TURZX-Monitor"
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -match 'turzx-monitor\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Unregister-ScheduledTask -TaskName "TURZX-Monitor" -Confirm:$false
Write-Host "Stopped and removed Scheduled Task 'TURZX-Monitor'." -ForegroundColor Yellow
