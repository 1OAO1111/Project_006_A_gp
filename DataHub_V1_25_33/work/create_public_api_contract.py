import os

content = """# Public API Contract v1 — DataHub

**Version:** 1.0
**Package version:** 0.2.0 (datahub-v1)
**Last verified:** 2026-07-13
**Source:** src/datahub.py

---

## 1. Stability Levels

| Level | Meaning | Breaking change policy |
|---|---|---|
| **Stable** | Public methods on `DataHub` instance. Guaranteed not to change signature or semantics between minor releases. | Requires major version bump. |
| **Internal** | Methods starting with `_`. May change without notice. | None — caller must not depend on these. |
| **Service property** | Properties like `daily_bar_service`, `stock_master_service`, `trade_calendar_service` that return service objects. The service object itself has a stable API documented separately. | Service method signatures follow Stable rules. Service creation arguments may change. |

## 2. DataHub Instance API

### Constructor

```python
DataHub(
    *,
    data_dir: str | Path | None = None,
    duckdb_path: str | Path | None = None,
    storage: StorageManager | None = None,
    manifest: ManifestManager | None = None,
) -> None
```

All parameters are keyword-only. Unknown kwargs raise `TypeError`.

### Lifecycle

| Method | Signature | Description |
|---|---|---|
| `close()` | `() -> None` | Close all owned resources once, including shared resources only once. Idempotent. |
| `__enter__` / `__exit__` | Context manager | `with DataHub(...) as hub: ...` calls `close()` on exit. |

### Stock Master

| Method | Description |
|---|---|
| `get_stock_list()` | Return list of all stocks in stock master. |
| `get_stock_info(symbol)` | Return info dict for a single symbol. |
| `search_stocks(query)` | Search stocks by name/code pattern. |
| `refresh_stock_master()` | Refresh stock master from configured provider. |
| `get_stock_sectors(symbol)` | Return sectors a stock belongs to. |

### Trade Calendar

| Method | Description |
|---|---|
| `get_trade_calendar(start, end)` | Get trade dates in range. |
| `get_trade_days(start, end)` | Alias for get_trade_calendar. |
| `is_trade_day(date)` | Check if a date is a trading day. |
| `first_trade_day_on_or_after(date)` | Find next trading day >= date. |
| `last_trade_day_on_or_before(date)` | Find previous trading day <= date. |
| `ensure_trade_calendar()` | Ensure calendar is populated. |
| `refresh_trade_calendar()` | Refresh calendar from provider. |
| `count_trade_calendar()` | Count total rows. |
| `count_trade_calendar_by_source()` | Count rows per source. |
| `get_trade_calendar_config()` | Get calendar config. |
| `set_trade_calendar_config(config)` | Set calendar config. |
| `get_trade_calendar_backend()` | Get backend type. |
| `set_trade_calendar_backend(backend)` | Set backend type. |
| `get_trade_calendar_default_source()` | Get default source. |
| `set_trade_calendar_default_source(source)` | Set default source. |
| `get_trade_calendar_default_ensure()` | Get auto-ensure flag. |
| `set_trade_calendar_default_ensure(flag)` | Set auto-ensure flag. |
| `assert_trade_calendar_ranges_consistent()` | Assert ranges match across backends. |
| `compare_trade_calendar_range(start, end)` | Compare range between backends. |
| `audit_trade_calendar_ranges()` | Audit and report range gaps. |
| `export_trade_calendar_audit_report(path)` | Export audit report to file. |
| `export_trade_calendar_audit_review(path)` | Export review report. |
| `export_trade_calendar_cutover_report(path)` | Export cutover gate report. |
| `evaluate_trade_calendar_provider_cutover()` | Evaluate provider cutover readiness. |
| `build_monthly_trade_calendar_audit_ranges()` | Build monthly audit ranges. |
| `classify_trade_calendar_audit_report(report)` | Classify audit results. |

### Daily Bar Core

| Method | Description |
|---|---|
| `get_daily_bars(symbol, start, end, adjust="none", freq="1d")` | Load daily bars from local store; fetch if empty or refresh. |
| `load_daily_bars(symbol, start, end, adjust="none", freq="1d")` | Load daily bars from local store only. |
| `save_daily_bars(bars_df)` | Save normalized daily bars into local store. |
| `fetch_daily_bars(symbol, start, end, adjust="none", freq="1d")` | Fetch daily bars from provider without saving. |
| `update_daily_bars(symbol, start, end, adjust="none", freq="1d")` | Fetch from provider and save to local store. |
| `get_adjusted_daily_bars(symbol, start, end, adjust, freq="1d")` | Load bars and return adjusted (qfq/hfq). |
| `validate_daily_bars(df)` | Raise ValueError when daily bars fail quality checks. |
| `evaluate_daily_bar_quality(df)` | Evaluate daily bar quality for an in-memory DataFrame. |
| `get_daily_bar_quality(symbol, start, end)` | Load daily bars from local store and evaluate quality. |
| `get_latest_daily_bar_date(symbol)` | Return latest stored daily bar trade_date for symbol. |
| `normalize_symbol(symbol)` | Normalize symbol format (e.g., "000001.SZ"). |

### Daily Bar Batch Operations

| Method | Description |
|---|---|
| `batch_update_daily_bars(symbols, start, end, adjust="none", freq="1d", batch_size=None)` | Batch update daily bars for multiple symbols. |
| `update_daily_bars_batch(symbols, start, end, adjust="none", freq="1d")` | Alias for batch_update_daily_bars. |
| `list_daily_bar_batches()` | List all batch jobs. |
| `get_daily_bar_batch_items(batch_id)` | Get items within a batch job. |
| `get_daily_bar_batch_run(batch_id)` | Get batch run status and metadata. |
| `get_daily_bar_batch_failures(batch_id)` | Get failed items in a batch job. |
| `retry_daily_bar_batch(batch_id, failures_only=False)` | Retry failed items in a batch job. |
| `delete_daily_bar_batch(batch_id)` | Delete a batch job record. |
| `purge_daily_bar_batches(days_old=None)` | Purge old batch records. |
| `update_daily_bars_batch_recoverable(...)` | Recoverable variant of batch update. |
| `update_daily_bars_incremental_batch(symbols, ...)` | Incrementally update batch. |
| `update_daily_bars_incremental_batch_recoverable(...)` | Recoverable incremental batch. |

### Daily Bar Universe

| Method | Description |
|---|---|
| `get_daily_bar_universe(start, end, adjust="none", freq="1d", min_symbols=None)` | Get symbols that have bars in the given date range. |

### Provider Router

| Method | Description |
|---|---|
| `enable_bar_provider_router()` | Enable the provider router. |
| `disable_bar_provider_router()` | Disable the provider router. |
| `has_bar_provider_router()` | Check if router is configured. |
| `is_bar_provider_router_enabled()` | Check if router is active. |
| `set_bar_provider_router(router)` | Set the provider router instance. |
| `bar_provider_router` | Property returning the router object. |
| `close_bar_provider_router()` | Close the router. |
| `get_bar_provider_router_status()` | Get router health status. |
| `get_route_details(symbol, start, end)` | Get route details for a request. |
| `get_source_health()` | Get health scores for all sources. |
| `adjust_daily_bars(df, adjust)` | Apply adjustment factors to a DataFrame. |
| `build_daily_bar_adjustment_factors(symbol, start, end)` | Build adjustment factors for a symbol. |

### Data Lineage & Manifest

| Method | Description |
|---|---|
| `get_manifest()` | Get the manifest manager. |
| `get_data_lineage_schema_versions()` | Get schema migration versions. |
| `get_dataset_versions()` | Get dataset version records. |
| `get_current_dataset_version(dataset)` | Get current version for a dataset. |
| `get_fetch_log()` | Get data fetch log. |
| `get_provider_runs()` | Get provider execution runs. |
| `get_data_quality_issues()` | Get quality issue records. |
| `resolve_data_quality_issue(issue_id, action)` | Resolve a quality issue. |
| `data_lineage_store` | Property returning the lineage store. |

### Sector Operations

| Method | Description |
|---|---|
| `get_sector_list()` | Return sector list with member counts. |
| `get_sector_members(sector_code)` | Return members of a sector. |
| `get_stock_sectors(symbol)` | Return sectors a stock belongs to. |
| `refresh_sectors()` | Force refresh sector snapshots. |

### Stock Master Service

| Method | Description |
|---|---|
| `stock_master_service` | Property returning the StockMasterService instance. |

### Trade Calendar Service

| Method | Description |
|---|---|
| `trade_calendar_service` | Property returning the TradeCalendarService instance. |

### Daily Bar Service

| Method | Description |
|---|---|
| `daily_bar_service` | Property returning the DailyBarService instance. |

### Daily Bar Batch Service

| Method | Description |
|---|---|
| `daily_bar_batch_service` | Property returning the DailyBarBatchService instance. |

## 3. Method Signature Guarantee

No public method signature will change between minor releases. Methods starting with `_` are internal and may change at any time.

## 4. Service Objects

Service properties (`daily_bar_service`, `stock_master_service`, `trade_calendar_service`, `daily_bar_batch_service`) return service objects whose public methods follow the same stability contract as DataHub methods. The service objects are created lazily via `@property` with caching.
"""

with open("docs/public_api_contract_v1.md", "w", encoding="utf-8") as f:
    f.write(content)
print(f"Created docs/public_api_contract_v1.md ({len(content)} bytes)")
