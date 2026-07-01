# Checkpoint 19: DataHub ProviderRouter Stage Summary

Records completion, stable boundaries, test layering, validation commands and future direction of the ProviderRouter stage.

---

## 1. Stage Goals

Checkpoint 19 completes the DataHub BarProviderRouter staging with:

1. Clear source routing boundaries
2. Stable offline checkpoint validation
3. Online smoke isolated from offline regression
4. ProviderRouter usage documentation
5. pytest marker registration
6. Checkpoint script unit test coverage
7. README entry notes

---

## 2. Completed Items

### 2.1 Checkpoint Validation Script

New: scripts/validate_datahub_checkpoint.py

Supported modes: offline, online, slow-online, all

Daily recommendation:
python scripts\validate_datahub_checkpoint.py --mode offline

### 2.2 Offline Validation Isolation

Offline includes:
1. pytest offline regression
2. compileall src tests

Offline excludes:
1. AkShare online smoke
2. BaoStock online smoke
3. slow_integration
4. Real network requests

### 2.3 AkShare ProviderRouter Online Smoke

New: scripts/smoke_datahub_akshare_provider_router.py

By default does not connect to network.

To enable real network access:
env:DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
python scripts\smoke_datahub_akshare_provider_router.py
Remove-Item Env:DATAHUB_RUN_AKSHARE_BAR_ONLINE

Or via checkpoint script:
python scripts\validate_datahub_checkpoint.py --mode online

### 2.4 BaoStock ProviderRouter Online Smoke

New: scripts/smoke_datahub_baostock_provider_router.py

By default does not connect to network.

To enable real network access:

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

Or via checkpoint script:

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

### 2.4 ProviderRouter Usage Documentation

New: docs/provider_router.md

Covers: source=auto default behavior, enable_bar_provider_router, source=akshare explicit path, source=baostock explicit path, AkShare not in auto downgrade chain, offline/online/slow-online boundaries.

### 2.5 Test Layering Documentation

New: docs/testing.md

Covers: offline/online/slow-online boundaries, integration marker usage, slow_integration marker usage, ProviderRouter tests use fake router/fake provider, online smoke skip and manual enable.

### 2.6 README Entry Notes

README supplemented with: ProviderRouter source boundaries, checkpoint validation commands, offline/online/slow-online differences, docs/provider_router.md entry, docs/testing.md entry, AkShare online smoke usage.

### 2.7 Checkpoint Script Tests

New: tests/test_validate_datahub_checkpoint.py

Covers: offline_steps exclude online smoke, offline pytest excludes integration markers, online_steps include AkShare smoke, online_steps set DATAHUB_RUN_AKSHARE_BAR_ONLINE, slow_online_steps set env vars, build_steps for all modes, unknown mode rejection.

### 2.8 pytest Marker Registration

Registered: integration, slow_integration
Purpose: avoid PytestUnknownMarkWarning

---

## 3. Stable Boundaries

### 3.1 source=auto default behavior

source=auto + enable_bar_provider_router=False -> legacy chain

1. Default stable behavior
2. Does not change historical DataHub behavior
3. Does not enter ProviderRouter by default

### 3.2 source=auto with ProviderRouter enabled

source=auto + enable_bar_provider_router=True -> ProviderRouter health routing chain

1. Requires explicit feature flag
2. Used for gray-scale verification
3. Selects Provider based on provider_order and health status

### 3.3 source=akshare

source=akshare -> explicit AkShareBarProvider path

1. Explicit source selection
2. Enters ProviderRouter even when flag is False
3. Verified via fake router offline tests
4. Real AkShare availability only in online smoke

### 3.4 source=baostock

source=baostock -> explicit BaoStockBarProvider path

1. Explicit source selection
2. Should not silently fallback to legacy
3. Online availability tests isolated from offline

### 3.5 AkShare and auto downgrade chain

Current: AkShare NOT included in source=auto downgrade chain by default.

Reasons:
1. AkShare is a real online data source
2. Remote endpoints may be temporarily unavailable
3. Default inclusion may change historical behavior
4. Whether to include should be controlled via provider_order

---

## 4. Recommended Validation Commands

### 4.1 Daily Development
python scripts\validate_datahub_checkpoint.py --mode offline

### 4.2 Checkpoint Script Tests Only
python -m pytest tests\test_validate_datahub_checkpoint.py -v

### 4.3 Manual Online Smoke
python scripts\validate_datahub_checkpoint.py --mode online

Or:
env:DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
python scripts\smoke_datahub_akshare_provider_router.py
Remove-Item Env:DATAHUB_RUN_AKSHARE_BAR_ONLINE

### 4.4 Slow Online Validation
python scripts\validate_datahub_checkpoint.py --mode slow-online

### 4.5 Pre-release Full Validation
python scripts\validate_datahub_checkpoint.py --mode all

---

## 5. FAQ and Troubleshooting

### 5.1 AkShare Network Errors in Offline

Symptoms: AkShare stock_zh_a_hist query failed, RemoteDisconnected, Connection aborted, Read timed out

Diagnosis: Real AkShare request triggered in offline tests.

Fix:
1. Use fake router/fake provider for routing tests
2. Add integration marker for online capability tests
3. Move smoke scripts to online mode
4. Do not let real network requests enter offline checkpoint

### 5.2 Online Smoke Skipped

Output: SKIPPED: set DATAHUB_RUN_AKSHARE_BAR_ONLINE=1...

This is normal. AkShare smoke defaults to no network access.

### 5.3 Online Smoke Network Transient Failure

Output: SKIPPED: AkShare online endpoint temporarily unavailable

Remote endpoint or network is temporarily unavailable. This does not indicate offline checkpoint failure.

### 5.4 Pytest Unknown Marker Warning

Output: PytestUnknownMarkWarning: Unknown pytest.mark.integration

Fix: Confirm integration and slow_integration are registered in pytest.ini

---

## 6. Regression Results

Current: 332 passed, 27 deselected, 0 failed

Includes:
- 323 original tests
- 9 checkpoint script unit tests

compileall: all passed

---

## 7. Future Direction

1. StockMasterProvider / stock basic info Provider
2. TradingCalendarProvider / trading calendar Provider
3. Multi-source data quality comparison and health observation interface

---

## 8. Change Log

| Date | Content | Author |
|------|---------|--------|
| 2026-06-29 | Initial version, ProviderRouter stage wrap-up | Codex |
### BaoStock ProviderRouter online smoke

已新增：

`	ext
scripts/smoke_datahub_baostock_provider_router.py
`

该脚本用于验证：

1. source="baostock" 可以进入显式 ProviderRouter 路径；
2. DataHub 会调用已配置的 bar_provider_router；
3. BaoStockBarProvider 可以返回真实在线数据；
4. 返回结果包含 source="baostock"；
5. smoke 输出 router calls，确认路由链路实际发生。

默认运行时不联网：

`powershell
python scripts\smoke_datahub_baostock_provider_router.py
`

预期：

`
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

真实联网运行：

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

也可以通过：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

成功示例：

`
rows: 22
source: baostock
`

稳定边界：

1. BaoStock smoke 不进入 offline checkpoint。
2. BaoStock smoke 只在 online / all 模式中运行。
3. 真实网络异常可以 skip。
4. ProviderRouter 配置错误、参数适配错误、source 缺失等内部错误必须失败。
### BaoStock ProviderRouter online smoke

已新增：

`	ext
scripts/smoke_datahub_baostock_provider_router.py
`

该脚本用于验证：

1. source="baostock" 可以进入显式 ProviderRouter 路径；
2. DataHub 会调用已配置的 bar_provider_router；
3. BaoStockBarProvider 可以返回真实在线数据；
4. 返回结果包含 source="baostock"；
5. smoke 输出 router calls，确认路由链路实际发生。

默认运行时不联网：

`powershell
python scripts\smoke_datahub_baostock_provider_router.py
`

预期：

`
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

真实联网运行：

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

也可以通过：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

成功示例：

`
rows: 22
source: baostock
`

稳定边界：

1. BaoStock smoke 不进入 offline checkpoint。
2. BaoStock smoke 只在 online / all 模式中运行。
3. 真实网络异常可以 skip。
4. ProviderRouter 配置错误、参数适配错误、source 缺失等内部错误必须失败。

## Online checkpoint contract

online 模式的固定步骤顺序为：

1. DataHub AkShare ProviderRouter online smoke
2. DataHub BaoStock ProviderRouter online smoke
3. online integration tests

该顺序由测试保护：

- tests/test_validate_datahub_checkpoint.py

online smoke 的默认 skip 行为由参数化测试保护：

- tests/test_smoke_provider_router_online_gating.py

说明：

1. offline checkpoint 不运行 AkShare / BaoStock 真实在线 smoke。
2. online checkpoint 会显式设置 DATAHUB_RUN_AKSHARE_BAR_ONLINE=1。
3. online checkpoint 会显式设置 DATAHUB_RUN_BAOSTOCK_ONLINE=1。
4. slow_integration 不属于普通 online checkpoint。

