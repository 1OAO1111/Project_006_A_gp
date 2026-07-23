# Run regression tests for DataHub V1
# Cross-platform: uses current Python environment, no hardcoded paths

Continue = "Stop"

# Locate project root relative to this script
 = Split-Path -Parent System.Management.Automation.InvocationInfo.MyCommand.Path
Set-Location 

Write-Host "=== DataHub V1 Regression ===" -ForegroundColor Cyan
Write-Host "Project root: " -ForegroundColor Gray
Write-Host ""

# Step 1: Clear pytest cache
Write-Host "=== Clearing pytest cache ===" -ForegroundColor Cyan
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue .pytest_cache
Write-Host "pytest cache cleared." -ForegroundColor Green
Write-Host ""

# Step 2: Syntax check via compileall
Write-Host "=== Syntax Check (compileall) ===" -ForegroundColor Cyan
python -m compileall -q src tests scripts 2>&1 | Out-Null
if ( -ne 0) { Write-Host "Syntax check failed!" -ForegroundColor Red; exit 1 }
Write-Host "Syntax check passed." -ForegroundColor Green
Write-Host ""

# Step 3: Run offline tests
Write-Host "=== Running Offline Tests ===" -ForegroundColor Cyan
python -m pytest tests -v -m "not integration and not slow_integration" --cache-clear -q
if ( -ne 0) { Write-Host "Tests failed!" -ForegroundColor Red; exit 1 }
Write-Host ""
Write-Host "All regression tests passed." -ForegroundColor Green
exit 0
