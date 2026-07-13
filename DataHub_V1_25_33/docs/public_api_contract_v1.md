# Public API Contract v1 — DataHub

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

| Method | Description |
|---|---|
| `close()` | Close all owned resources once, including shared resources only once. |

### All Public Methods

﻿| `adjust_daily_bars` | (no description) |
| `assert_trade_calendar_ranges_consistent` | (no description) |
| `audit_trade_calendar_ranges` | (no description) |
| `bar_provider_router` | (no description) |
| `batch_update_daily_bars` | (no description) |
| `build_daily_bar_adjustment_factors` | (no description) |
| `build_monthly_trade_calendar_audit_ranges` | (no description) |
| `classify_trade_calendar_audit_report` | (no description) |
| `close` | Close all owned resources once, including shared resources only once. |
| `close_bar_provider_router` | (no description) |
| `compare_trade_calendar_range` | (no description) |
| `count_trade_calendar` | (no description) |
| `count_trade_calendar_by_source` | (no description) |
| `daily_bar_batch_service` | (no description) |
| `daily_bar_batch_service` | (no description) |
| `daily_bar_service` | (no description) |
| `daily_bar_service` | (no description) |
| `data_lineage_store` | (no description) |
| `delete_daily_bar_batch` | (no description) |
| `disable_bar_provider_router` | (no description) |
| `enable_bar_provider_router` | (no description) |
| `ensure_trade_calendar` | (no description) |
| `evaluate_daily_bar_adjustment_quality` | (no description) |
| `evaluate_daily_bar_quality` | Evaluate daily bar quality for an in-memory DataFrame. |
| `evaluate_trade_calendar_provider_cutover` | (no description) |
| `export_trade_calendar_audit_report` | (no description) |
| `export_trade_calendar_audit_review` | (no description) |
| `export_trade_calendar_cutover_report` | (no description) |
| `fetch_daily_bars` | Fetch daily bars from provider without saving. |
| `first_trade_day_on_or_after` | (no description) |
| `first_trade_day_on_or_after_by_backend` | (no description) |
| `get_adjusted_daily_bars` | Load daily bars by start/end and return qfq/hfq adjusted bars. |
| `get_bar_provider_router_status` | (no description) |
| `get_bars` | (no description) |
| `get_current_dataset_version` | (no description) |
| `get_daily_bar_batch_failures` | (no description) |
| `get_daily_bar_batch_items` | (no description) |
| `get_daily_bar_batch_run` | (no description) |
| `get_daily_bar_quality` | Load daily bars from local store and evaluate quality. |
| `get_daily_bar_universe` | (no description) |
| `get_daily_bars` | Load daily bars from local store first; fetch if empty or refresh. |
| `get_data_lineage_schema_versions` | (no description) |
| `get_data_quality_issues` | (no description) |
| `get_dataset_versions` | (no description) |
| `get_fetch_log` | (no description) |
| `get_latest_daily_bar_date` | Return latest stored daily bar trade_date for symbol. |
| `get_manifest` | (no description) |
| `get_provider_runs` | (no description) |
| `get_route_details` | (no description) |
| `get_sector_list` | ���ذ���б����Ա������ |
| `get_sector_members` | ��������������Ʒ��سɷֹɡ� |
| `get_source_health` | (no description) |
| `get_stock_info` | (no description) |
| `get_stock_list` | (no description) |
| `get_stock_sectors` | ����һֻ��Ʊ�����顣 |
| `get_trade_calendar` | (no description) |
| `get_trade_calendar_backend` | (no description) |
| `get_trade_calendar_backend_policy` | (no description) |
| `get_trade_calendar_config` | (no description) |
| `get_trade_calendar_default_ensure` | (no description) |
| `get_trade_calendar_default_source` | (no description) |
| `get_trade_days` | (no description) |
| `get_trade_days_by_backend` | (no description) |
| `has_bar_provider_router` | (no description) |
| `is_bar_provider_router_enabled` | (no description) |
| `is_trade_day` | (no description) |
| `last_trade_day_on_or_before` | (no description) |
| `last_trade_day_on_or_before_by_backend` | (no description) |
| `list_daily_bar_batches` | (no description) |
| `load_daily_bars` | Load daily bars from local store. |
| `normalize_symbol` | (no description) |
| `purge_daily_bar_batches` | (no description) |
| `refresh_sectors` | ǿ��ˢ�°����ա� |
| `refresh_stock_master` | (no description) |
| `refresh_trade_calendar` | (no description) |
| `resolve_data_quality_issue` | (no description) |
| `retry_daily_bar_batch` | (no description) |
| `save_daily_bars` | Save normalized daily bars into local store. |
| `search_stocks` | (no description) |
| `set_bar_provider_router` | (no description) |
| `set_trade_calendar_backend` | (no description) |
| `set_trade_calendar_config` | (no description) |
| `set_trade_calendar_default_ensure` | (no description) |
| `set_trade_calendar_default_source` | (no description) |
| `stock_master_service` | (no description) |
| `stock_master_service` | (no description) |
| `trade_calendar_service` | (no description) |
| `trade_calendar_service` | (no description) |
| `update_daily_bars` | Fetch daily bars from provider and save them into local store. |
| `update_daily_bars_batch` | Fetch and save daily bars for multiple symbols. |
| `update_daily_bars_batch_recoverable` | (no description) |
| `update_daily_bars_from_stock_master` | (no description) |
| `update_daily_bars_from_stock_master_recoverable` | (no description) |
| `update_daily_bars_incremental` | Incrementally update daily bars from the next date after local latest date. |
| `update_daily_bars_incremental_batch` | Incrementally update daily bars for multiple symbols. |
| `update_daily_bars_incremental_batch_recoverable` | (no description) |
| `update_daily_bars_incremental_from_stock_master` | (no description) |
| `update_daily_bars_incremental_from_stock_master_recoverable` | (no description) |
| `update_latest_bars` | ��ָ����Ʊ��Ƶ���Զ����뵽��ǰ���¿��� K �ߡ� |
| `validate_daily_bars` | Raise ValueError when daily bars fail quality checks. |

--- Total rows: 100 ---

---

## 3. Method Signature Guarantee

No public method signature will change between minor releases. Methods starting with `_` are internal and may change at any time.

## 4. Service Objects

Service properties (`daily_bar_service`, `stock_master_service`, `trade_calendar_service`, `daily_bar_batch_service`) return service objects whose public methods follow the same stability contract as DataHub methods. The service objects are created lazily via `@property` with caching.
