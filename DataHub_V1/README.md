# DataHub V1 - A股量化数据获取系统

## 架构

策略层只通过 `DataHub.get_bars()` 获取数据，不直接接触任何数据源 API。

## 模块

| 模块 | 职责 |
|------|------|
| config.py | 全局配置 |
| schemas.py | PyArrow Schema |
| symbols.py | 代码统一 |
| calendar.py | 交易日历 |
| health.py | 健康度追踪 |
| router.py | 动态路由 |
| manifest.py | 增量管理 |
| validation.py | 数据校验 |
| reconcile.py | 跨源校验 |
| storage.py | Parquet + DuckDB |
| datahub.py | 统一入口 |
| sources/ | 数据源适配器 |

## 数据流

策略 → DataHub → Normalizer → Manifest → Router → Adapter → Validator → Storage → 标准数据

## 原则

- raw 层多源并存
- processed 层只保留主源标准版本
- 策略层永远不面对多源冲突
## ProviderRouter 与验收说明

当前 DataHub 已支持 BarProviderRouter 渐进接入，用于管理多行情 Provider 的显式路由和健康降级。

### ProviderRouter 行为边界

```text
source="auto" + enable_bar_provider_router=False -> legacy 链路
source="auto" + enable_bar_provider_router=True  -> ProviderRouter 健康路由链
source="akshare"                                  -> 显式 AkShareBarProvider 路径
source="baostock"                                 -> 显式 BaoStockBarProvider 路径
```

说明：

1. `source="auto"` 默认保持 legacy 行为。
2. ProviderRouter 接管 `source="auto"` 必须显式开启 `enable_bar_provider_router=True`。
3. `source="akshare"` / `source="baostock"` 是显式 Provider 路径。
4. AkShare 不默认加入 `source="auto"` 降级链，需要通过 provider_order 显式配置。

详细说明见 `docs/provider_router.md`。

### 测试分层

测试分为三层：offline / online / slow-online。

```powershell
# 日常开发（离线）
python scripts\validate_datahub_checkpoint.py --mode offline

# 在线 smoke
python scripts\validate_datahub_checkpoint.py --mode online

# 慢速全量验收
python scripts\validate_datahub_checkpoint.py --mode slow-online

# 发布前完整验收
python scripts\validate_datahub_checkpoint.py --mode all
```

详细说明见 `docs/testing.md`。
### AkShare online smoke

AkShare ProviderRouter smoke 默认不联网。

直接运行：

```powershell
python scripts\smoke_datahub_akshare_provider_router.py
```

默认会跳过：

```
SKIPPED: set DATAHUB_RUN_AKSHARE_BAR_ONLINE=1 to run AkShare ProviderRouter online smoke.
```

如需真实联网验证，执行：

```powershell
$env:DATAHUB_RUN_AKSHARE_BAR_ONLINE="1"
python scripts\smoke_datahub_akshare_provider_router.py
Remove-Item Env:DATAHUB_RUN_AKSHARE_BAR_ONLINE
```

或通过 checkpoint 脚本运行：

```powershell
python scripts\validate_datahub_checkpoint.py --mode online
```

说明：
- offline checkpoint 不运行真实 AkShare smoke。
- online / slow-online 才允许访问真实在线数据源。
### BaoStock online smoke

BaoStock ProviderRouter smoke 默认不联网。

直接运行：

`powershell
python scripts\smoke_datahub_baostock_provider_router.py
`

默认会跳过：

`
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

如需真实联网验证：

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

或运行：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

说明：

- offline checkpoint 不运行真实 BaoStock smoke。
- online / slow-online 才允许访问真实在线数据源。
### BaoStock online smoke

BaoStock ProviderRouter smoke 默认不联网。

直接运行：

`powershell
python scripts\smoke_datahub_baostock_provider_router.py
`

默认会跳过：

`
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

如需真实联网验证：

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

或运行 online checkpoint：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

说明：

- offline checkpoint 不运行真实 BaoStock smoke。
- online checkpoint 会运行 BaoStock ProviderRouter smoke。
- BaoStock 网络异常可以 skip，但脚本内部错误应失败暴露。
### BaoStock online smoke

BaoStock ProviderRouter smoke 默认不联网。

直接运行：

`powershell
python scripts\smoke_datahub_baostock_provider_router.py
`

默认会跳过：

`
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

如需真实联网验证：

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

或运行 online checkpoint：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

说明：

- offline checkpoint 不运行真实 BaoStock smoke。
- online checkpoint 会运行 BaoStock ProviderRouter smoke。
- BaoStock 网络异常可以 skip，但脚本内部错误应失败暴露。
### Online checkpoint

运行：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

执行顺序：

1. AkShare ProviderRouter online smoke
2. BaoStock ProviderRouter online smoke
3. online integration tests

online 模式会显式开启：

- DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
- DATAHUB_RUN_BAOSTOCK_ONLINE=1

offline 模式不会访问真实 AkShare / BaoStock。
### ProviderRouter online smoke helpers

AkShare 与 BaoStock ProviderRouter online smoke 共享：

`	ext
scripts/smoke_provider_router_utils.py
`

该 helper 统一处理：

1. online transient error 判断；
2. DataFrame 非空校验；
3. source 列校验；
4. source 值校验。

默认 smoke 不联网：

`powershell
python scripts\smoke_datahub_akshare_provider_router.py
python scripts\smoke_datahub_baostock_provider_router.py
`

真实在线验证：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

