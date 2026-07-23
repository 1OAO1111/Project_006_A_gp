param(
    [string]$TaskName = "DataHub-Daily-1m-Archive",

    [Parameter(Mandatory = $true)]
    [string]$ProjectRoot,

    [Parameter(Mandatory = $true)]
    [string]$PythonExe,

    [string]$RunTime = "18:00",

    [string]$SymbolsFile = "",

    [switch]$StopProviderAfterRun,

    [switch]$RunWithHighestPrivileges
)

$ErrorActionPreference = "Stop"

$ProjectRoot = [System.IO.Path]::GetFullPath($ProjectRoot)
$PythonExe = [System.IO.Path]::GetFullPath($PythonExe)

if (-not (Test-Path -LiteralPath $ProjectRoot -PathType Container)) {
    throw "ProjectRoot does not exist: $ProjectRoot"
}
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw "PythonExe does not exist: $PythonExe"
}

$RunnerScript = Join-Path $ProjectRoot "scripts\run_daily_archive.py"
if (-not (Test-Path -LiteralPath $RunnerScript -PathType Leaf)) {
    throw "Runner script does not exist: $RunnerScript"
}

if ([string]::IsNullOrWhiteSpace($SymbolsFile)) {
    $SymbolsFile = Join-Path $ProjectRoot "config\archive_symbols.txt"
} else {
    $SymbolsFile = [System.IO.Path]::GetFullPath($SymbolsFile)
}
if (-not (Test-Path -LiteralPath $SymbolsFile -PathType Leaf)) {
    throw "Symbols file does not exist: $SymbolsFile"
}

try {
    $At = [DateTime]::ParseExact(
        $RunTime,
        "HH:mm",
        [System.Globalization.CultureInfo]::InvariantCulture
    )
} catch {
    throw "RunTime must use HH:mm format, for example 18:00."
}

$Arguments = @(
    "-m",
    "scripts.run_daily_archive",
    "--symbols-file",
    ('"{0}"' -f $SymbolsFile)
)
if ($StopProviderAfterRun) {
    $Arguments += "--stop-provider-after-run"
}
$ArgumentString = $Arguments -join " "

$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument $ArgumentString `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger `
    -Weekly `
    -WeeksInterval 1 `
    -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
    -At $At

$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 4)

$UserId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$RunLevel = if ($RunWithHighestPrivileges) { "Highest" } else { "Limited" }
$Principal = New-ScheduledTaskPrincipal `
    -UserId $UserId `
    -LogonType Interactive `
    -RunLevel $RunLevel

$Task = New-ScheduledTask `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal

Register-ScheduledTask `
    -TaskName $TaskName `
    -InputObject $Task `
    -Force | Out-Null

Write-Host "Task installed successfully."
Write-Host "Task name   : $TaskName"
Write-Host "Schedule    : Monday-Friday at $RunTime"
Write-Host "Python      : $PythonExe"
Write-Host "Project root: $ProjectRoot"
Write-Host "Symbols file: $SymbolsFile"
Write-Host "Manual test : Start-ScheduledTask -TaskName `"$TaskName`""
