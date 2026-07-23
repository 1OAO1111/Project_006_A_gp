param(
    [string]$TaskName = "DataHub-Daily-1m-Archive"
)

$ErrorActionPreference = "Stop"

$Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $Task) {
    Write-Host "Task does not exist: $TaskName"
    exit 0
}

Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Task uninstalled: $TaskName"
Write-Host "Code, archive_state, cache data, and manually started free-stockdb processes were not changed."
