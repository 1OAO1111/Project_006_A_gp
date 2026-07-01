cd D:\Workspace\Projects\Project_006_A_gp\DataHub_V1

Write-Host "=== Syntax Check ===" -ForegroundColor Cyan
python -m py_compile src\datahub.py src\frequency.py src\coverage.py src\sector.py src\sector_store.py src\providers\tdx\sector.py
if ($LASTEXITCODE -ne 0) { Write-Host "Syntax check failed!" -ForegroundColor Red; exit 1 }
Write-Host "Syntax check passed." -ForegroundColor Green

Write-Host ""
Write-Host "=== Regression Tests ===" -ForegroundColor Cyan
python -m pytest tests\test_frequency.py tests\test_coverage.py tests\test_datahub_incremental.py tests\test_datahub_latest_update.py tests\test_tdx_sector_provider.py tests\test_sector.py tests\test_datahub_sector.py -v
if ($LASTEXITCODE -ne 0) { Write-Host "Tests failed!" -ForegroundColor Red; exit 1 }
Write-Host ""
Write-Host "All regression tests passed." -ForegroundColor Green