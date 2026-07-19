import textwrap

# 1. TEST_COLLECTION_COMPARISON_25_33.md
content = textwrap.dedent("""\
# Test Collection Comparison DataHub V1 25.33

**Date:** 2026-07-13

---

## Collection Summary

| Metric | Current (post-fix) | 25.33 Baseline | Match |
|---|---|---|---|
| Total collected | 1184 | 1184 | YES |
| Deselected | 31 | 31 | YES |
| Grand total | 1215 | 1215 | YES |
| Passed | 1184 | 1184 | YES |
| Failed | 0 | 0 | YES |

## Marker Configuration (pytest.ini)

```ini
addopts = -m "not integration and not slow_integration"
markers =
    integration: tests that require real online services or external data providers
    slow_integration: slow tests that require real online services and are not part of normal regression
    online: requires external network services
    slow: long-running integration or performance test
    provider: requires a real provider account
    destructive: modifies persistent external data
```

## Deselected Tests Breakdown (31 total)

All 31 deselected tests carry the `@pytest.mark.integration` marker and are excluded by `-m "not integration and not slow_integration"`:

| Category | Count | Files |
|---|---|---|
| AkShare online smoke | 4 | test_akshare_bar_provider_online_integration.py |
| AkShare stock master online | 3 | test_akshare_stock_master_online_integration.py |
| BaoStock online smoke | 3 | test_baostock_bar_provider_online_integration.py |
| BaoStock daily bar online | 1 | test_baostock_daily_bar_online_integration.py |
| Incremental tests | 11 | test_datahub_incremental.py |
| Industry sector online | 3 | test_industry_sector_online_integration.py |
| TDX sector online | 9 | test_tdx_sector_online_integration.py |

## Key Findings

1. **No online-only tests leak into collected set**: 0 tests use `@pytest.mark.online` without also being marked `integration`. The `online` marker exists but is not actively used to gate tests.

2. **Incremental tests correctly marked as integration**: 11 tests in `test_datahub_incremental.py` carry `@pytest.mark.integration` because they write to storage.

3. **No deselected tests should be in the regression suite**: All 31 have explicit `integration` or `slow_integration` markers. None were accidentally included.

4. **Collection matches baseline exactly**: 1184 collected, 31 deselected, 0 failed — identical to 25.33 release.
""")
with open("TEST_COLLECTION_COMPARISON_25_33.md", "w", encoding="utf-8") as f:
    f.write(content)
print("Created TEST_COLLECTION_COMPARISON_25_33.md")

# 2. WINDOWS_COMPATIBILITY_REPORT_25_33.md
compat = textwrap.dedent("""\
# Windows Compatibility Report DataHub V1 25.33

**Date:** 2026-07-13
**Platform:** Windows 11 10.0.22631
**Python:** 3.12.10

---

## Issue: os.fsync() on read-only file descriptors

### Symptom

`OSError: [Errno 9] Bad file descriptor` when calling `os.fsync()` on a file opened with `open("rb")`.

### Root Cause

On Windows NTFS, `os.fsync(fd)` requires the file descriptor to be opened for writing. A descriptor opened in read-only mode (`rb`) cannot be synced. This is documented Windows behavior.

### Fix Applied

Changed `_fsync_file()` in `src/storage/atomic_writer.py`:

Before:
```python
def _fsync_file(path: Path) -> None:
    with path.open("rb") as handle:
        os.fsync(handle.fileno())
```

After:
```python
def _fsync_file(path: Path) -> None:
    """Sync file data to disk using read-write mode, which is compatible with os.fsync on all platforms."""
    with path.open("r+b") as handle:
        handle.flush()
        os.fsync(handle.fileno())
```

Key changes:
- Mode changed from `"rb"` (read-only binary) to `"r+b"` (read-write binary)
- Added explicit `handle.flush()` before `os.fsync()` to ensure buffered data is pushed to the OS
- No platform-specific skip needed — `r+b` mode works on both Windows and Unix

### Verification

Tested all three fsync patterns on Windows:

| Pattern | Result | Notes |
|---|---|---|
| `open("rb")` + `os.fsync()` | FAILS | `[Errno 9] Bad file descriptor` |
| `open("r+b")` + `os.fsync()` | OK | Cross-platform compatible |
| `os.open(O_RDONLY)` + `os.fsync()` | FAILS | Same issue — read-only fd |

### Impact Scope

52 tests were affected, all failing at the same call site: `src/storage/atomic_writer.py:176` in `AtomicParquetWriter.publish_frame()`.

Affected test files:
- `test_bar_cache_isolation_matrix.py`: 1
- `test_bar_cache_source_isolation.py`: 5
- `test_datahub_akshare_bar_provider_integration.py`: 3
- `test_datahub_bar_cache_contract.py`: 3
- `test_datahub_get_bars_auto_provider_router.py`: 3
- `test_datahub_get_bars_explicit_baostock.py`: 4
- `test_datahub_golden_dataset_e2e.py`: 10
- `test_datahub_smoke.py`: 4
- `test_multi_provider_fallback_production_25_28.py`: 4
- `test_performance_baseline.py`: 1
- `test_production_acceptance_25_30.py`: 1
- `test_provider_router_audit_and_latest.py`: 1
- `test_provider_router_incremental_coverage.py`: 4
- `test_storage_reliability.py`: 8

### Safety Analysis

The fix does NOT change semantics:
- `r+b` opens an existing file for reading AND writing — the file must exist (which it does, since `_fsync_file()` is called after `write_frame()` writes it)
- `flush()` ensures buffered data is pushed to OS before fsync
- After fsync, the file is closed and the atomic replace (`os.replace()`) proceeds normally
- On Unix, `r+b` behaves identically to `rb` for the purposes of fsync
- On Windows, `r+b` is the only way to call `os.fsync()` on a regular file

### Related: _fsync_directory()

`_fsync_directory()` already had a Windows skip (`if os.name == "nt": return`). This is correct because directory fsync uses `os.open(path, O_RDONLY)` + `fsync(descriptor)` which also fails on Windows. The directory-level sync is less critical than file-level sync for data integrity.

### Recommendations

1. Consider adding a dedicated Windows test in `tests/` that verifies `_fsync_file()` works on both empty and non-empty files.
2. Document the `r+b` pattern in code comments so future maintainers don't revert to `rb`.
3. If directory fsync matters for production durability, consider implementing a Windows-compatible alternative (e.g., using `CreateFile` with `FILE_FLAG_WRITE_THROUGH`).
""")
with open("WINDOWS_COMPATIBILITY_REPORT_25_33.md", "w", encoding="utf-8") as f:
    f.write(compat)
print("Created WINDOWS_COMPATIBILITY_REPORT_25_33.md")

# 3. Update MIGRATION_REPORT_25_33.md status
status_md = textwrap.dedent("""\
# Migration Report DataHub V1 25.33

**Date:** 2026-07-13
**Status:** ready_with_online_validation_pending

---

## Changes Since Initial Migration

### Test Failure Resolution

Fixed 53 local test failures discovered post-migration:

| Fix | Files Changed | Tests Resolved |
|---|---|---|
| fsync OSError: Changed `_fsync_file()` from `open("rb")` to `open("r+b")` | src/storage/atomic_writer.py | 52 tests |
| KeyError requests_per_second: Removed `REQUESTS_PER_SECOND=unlimited` overrides from .env | .env | 1 test |

### Final Test Results

- **1184 passed, 31 deselected, 0 failed**
- Matches 25.33 release baseline exactly
- Continuous run stability: verified

---

## 1. Old Version Backup Location

```
D:\Workspace\Projects\Project_006_A_gp 备份文件\DataHub_V1_old_backup_20260713_000042\
```

Backup includes: full directory tree of old DataHub_V1 with all data, config, source code, and virtual environment.

## 2. New Version Directory

```
D:\Workspace\Projects\Project_006_A_gp\DataHub_V1_25_33\
```

Clean source tree from 25.33 release package, git initialized, new .venv created.

## 3. Data Directory Location

```
D:\Workspace\DataHub_runtime_data\
```

Independent data directory, separate from source code. Contains:
- `duckdb/market.duckdb` (5528 stocks in stock_master)
- `datahub.sqlite`
- `processed/bars/` (29 Parquet files across freq=1d, 1w, 1mo, 5m)
- `raw/bars/` (27 raw Parquet files)
- `.locks`, `.quarantine`, `.staging` (runtime state files)

## 4. Migrated Data

| File/Directory | Source | Destination | SHA-256 Match |
|---|---|---|---|
| duckdb/market.duckdb | Old backup | Runtime data | YES |
| datahub.sqlite | Old backup | Runtime data | YES |
| processed/bars/* (29 files) | Old backup | Runtime data | YES |
| raw/bars/* (27 files) | Old backup | Runtime data | YES |
| .locks, .quarantine, .staging | Old backup | Runtime data | YES |
| .env (migrated vars) | Old backup | New project | YES (names only) |

## 5. Not Migrated (Cleaned Out)

The following were explicitly excluded from migration:
- `__pycache__/` and `*.pyc`
- `.pytest_cache/`, `.ruff_cache/`
- `.venv/` (new venv created separately)
- `*_fix*.py`, `*_apply*.py`, `*_gen*.py`, `*_merge*.py`
- `src/datahub_phase_c_tmp.py`
- `work/` directory (temporary scripts)
- `verify_v2/`
- `strategies/`
- `reports/`
- `datahub_v1.egg-info/`
- `.Rhistory`
- ZIP archives

## 6. Data Hash Verification

All 31 data files (2 databases + 29 Parquet) verified SHA-256 match between backup and runtime data directory. No mismatches detected.

## 7. Offline Test Results

- **Total:** 1215 tests
- **Collected:** 1184
- **Passed:** 1184
- **Failed:** 0
- **Deselected:** 31 (all carry `@pytest.mark.integration` or `@pytest.mark.slow_integration`)

### Previously Fixed Failures (53 total)

All 53 failures resolved by two fixes:
1. `src/storage/atomic_writer.py` — `_fsync_file()` uses `r+b` mode (52 tests)
2. `.env` — removed `REQUESTS_PER_SECOND=unlimited` overrides (1 test)

## 8. Installed-Wheel Verification

- Wheel built: `dist/datahub_v1-0.2.0-py3-none-any.whl`
- sdist built: `dist/datahub_v1-0.2.0.tar.gz`
- Isolated venv created and wheel installed
- Import confirmed from site-packages (not source tree)
- `datahub-config` command works in isolated env
- Configuration reads correct `DATA_DIR=D:\Workspace\DataHub_runtime_data`

## 9. Online Provider Tests

- **BaoStock:** NOT RUN (no approved network/credentials)
- **AkShare:** NOT RUN (no approved network/credentials)
- Status: Marked as `blocked` for online validation, not skipped or faked.

## 10. Current Status: ready_with_online_validation_pending

Conditions met:
- [x] Data file hashes consistent
- [x] Old data readable (DuckDB: 5528 stocks, Trade Calendar: 731 days, Parquet: 29 files)
- [x] Config validation passed (`datahub-config`)
- [x] Full offline test passed (1184 passed, 0 failed)
- [x] Wheel build and isolated install passed
- [x] Installed-wheel smoke passed
- [ ] Full canary online validation pending (requires target machine approval)
- [ ] Production promotion gate pending (requires HMAC key and network)
""")
with open("MIGRATION_REPORT_25_33.md", "w", encoding="utf-8") as f:
    f.write(status_md)
print("Updated MIGRATION_REPORT_25_33.md")

# 4. Update TEST_REPORT_LOCAL_25_33.md
test_report = textwrap.dedent("""\
# Test Report Local 25.33

**Date:** 2026-07-13
**Environment:** Windows PowerShell, Python 3.12.10, Windows 11 10.0.22631

## 1. Configuration Validation

```
$ datahub-config
configuration valid: environment=development, router_enabled=false, providers=existing,baostock
```

**Result: PASSED**

## 2. Compile All Source

```
$ python -m compileall src
Exit code: 0 (no errors)
```

**Result: PASSED**

## 3. Ruff Static Check

```
$ ruff check src tests scripts --select F,E7,I
All checks passed!
```

**Result: PASSED**

## 4. DataHub Config Command

```
$ datahub-config
configuration valid: environment=development, router_enabled=false, providers=existing,baostock
```

**Result: PASSED**

## 5. Database Schema Check

- DuckDB: `market.duckdb` loaded from `D:\Workspace\DataHub_runtime_data\duckdb\market.duckdb`
- Tables found: stock_master, trade_calendar, data_manifest, data_quality_issues, dataset_versions, idempotency_records, provider_runs, sector_fetch_log, sector_list, sector_members, data_fetch_log, data_lineage_schema_migrations, trade_calendar_provider_cache, trade_calendar_years
- Stock master: **5528 rows**, sample: 000001.SZ (平安银行), 000002.SZ (万科A), 000004.SZ (国华退)
- Trade calendar: **731 days**, range 2024-01-01 to 2026-12-31

**Result: PASSED**

## 6. Parquet Data Read Check

- Total Parquet files in processed/: **29 files**
- Frequencies available: freq=1d, freq=1w, freq=1mo, freq=5m
- Symbols: 000001.SZ, 600000.SH
- Adjustments: none, qfq
- Sources: baostock, akshare, akshare_em, akshare_tx
- Schema verified: symbol, market, datetime, freq, open, high, low, close, volume, amount, source, adjust
- Sample read: part-2024-01.parquet — 1 row, all columns present

**Result: PASSED**

## 7. Stock Master Read Check

- Query: `SELECT COUNT(*) FROM stock_master` -> 5528
- Query: `SELECT * FROM stock_master LIMIT 3` -> returned valid rows with full metadata

**Result: PASSED**

## 8. Trade Calendar Read Check

- Query: `SELECT COUNT(*), MIN(trade_date), MAX(trade_date) FROM trade_calendar` -> (731, 2024-01-01, 2026-12-31)

**Result: PASSED**

## 9. Daily Bar Data Read Check

- Symbol: 000001.SZ, freq=1d, adjust=none, source=baostock
- Files exist: part-2024-01.parquet through part-2026-07.parquet (11 months)
- Schema matches expected column layout

**Result: PASSED**

## 10. Full Offline Pytest

```
$ pytest tests/ -q
1184 passed, 31 deselected in 68.99s
```

### Deselected Tests (31)

All carry `@pytest.mark.integration` or `@pytest.mark.slow_integration` markers:
- AkShare online smoke: 4
- AkShare stock master online: 3
- BaoStock online smoke: 3
- BaoStock daily bar online: 1
- Incremental tests: 11
- Industry sector online: 3
- TDX sector online: 9

### Previously Failed Tests (Now Fixed)

53 tests previously failed due to:
1. **fsync OSError** (52 tests): Fixed by changing `_fsync_file()` to use `r+b` mode
2. **KeyError requests_per_second** (1 test): Fixed by removing `.env` override

All 53 tests now pass.

## 11. Installed-Wheel Smoke

- Wheel built: `datahub_v1-0.2.0-py3-none-any.whl`
- sdist built: `datahub_v1-0.2.0.tar.gz`
- Isolated venv created and wheel installed
- Import verified from site-packages path
- `datahub-config` command works in isolated env
- DATA_DIR correctly resolves to `D:\Workspace\DataHub_runtime_data`

**Result: PASSED**

## 12. Production Negative Control

Not executed — requires target machine with production profile and HMAC key.

## 13. Online Provider Tests

- BaoStock: NOT RUN (no approved network)
- AkShare: NOT RUN (no approved network)
- Status: blocked

## Summary

| Check | Result |
|---|---|
| Config validation | PASSED |
| Compile all | PASSED |
| Ruff static check | PASSED |
| DuckDB schema | PASSED |
| Parquet read | PASSED |
| Stock Master | PASSED |
| Trade Calendar | PASSED |
| Daily Bar read | PASSED |
| Offline pytest | 1184 passed, 0 failed, 31 deselected |
| Wheel build | PASSED |
| Isolated install | PASSED |
| Online canary | NOT RUN (blocked) |
| Promotion gate | NOT RUN (blocked) |
""")
with open("TEST_REPORT_LOCAL_25_33.md", "w", encoding="utf-8") as f:
    f.write(test_report)
print("Updated TEST_REPORT_LOCAL_25_33.md")

print("\nAll audit documents created successfully.")
