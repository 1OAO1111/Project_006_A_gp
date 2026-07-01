# DataHub ProviderRouter 使用说明

本文档说明 DataHub 中 BarProviderRouter 的使用边界、启用方式、显式 source 行为、`source="auto"` 行为，以及离线 / 在线验收方式。

---

## 1. 当前设计目标

ProviderRouter 的目标是为 DataHub 行情数据提供可渐进切换的多数据源路由能力。

当前阶段重点不是一次性替换原有行情主链路，而是在保持旧逻辑稳定的前提下，逐步增加：

1. 显式数据源路由能力；
2. `source="auto"` 健康路由能力；
3. BaoStock / AkShare 等独立 Provider 接入能力；
4. 在线 Provider smoke 验证能力；
5. 离线回归与在线验收隔离能力。

---

## 2. 核心原则

当前 ProviderRouter 遵循以下原则：

1. DataHub 默认行为不改变。
2. `source="auto"` 默认仍走 legacy 行情链路。
3. ProviderRouter 接管 `source="auto"` 必须显式开启 feature flag。
4. `source="akshare"` 和 `source="baostock"` 属于显式 Provider 路径。
5. AkShare 不默认加入 `source="auto"` 降级链。
6. 在线测试必须和离线回归隔离。

---

## 3. Source 行为边界

### 3.1 `source="auto"` + `enable_bar_provider_router=False`

`source="auto"` + `enable_bar_provider_router=False` -> legacy 链路

这是 DataHub 的默认稳定行为。

```python
from src.datahub import DataHub

hub = DataHub(enable_bar_provider_router=False)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="auto",
)

hub.close()
```

含义：

1. 不启用 ProviderRouter 接管。
2. 继续使用 DataHub 原有行情逻辑。
3. 不改变历史用户行为。
4. 不触发 AkShare / BaoStock ProviderRouter 自动降级链。

### 3.2 `source="auto"` + `enable_bar_provider_router=True`

`source="auto"` + `enable_bar_provider_router=True` -> ProviderRouter 健康路由链

```python
from src.datahub import DataHub

hub = DataHub(enable_bar_provider_router=True)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="auto",
)

hub.close()
```

含义：

1. 显式启用 ProviderRouter 接管 `source="auto"`。
2. 路由器按照 provider_order 选择可用 Provider。
3. HealthAwareBarProviderRouter 会根据健康状态进行自动降级。
4. 该模式适合灰度验证，不是默认行为。

### 3.3 `source="akshare"`

`source="akshare"` -> 显式 ProviderRouter 路径

```python
from src.datahub import DataHub

hub = DataHub(enable_bar_provider_router=False)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="akshare",
)

hub.close()
```

含义：

1. `source="akshare"` 是显式 source。
2. 即使 `enable_bar_provider_router=False`，也应该进入 AkShareBarProvider 路径。
3. 该路径用于用户明确指定 AkShare 数据源。
4. 如果未配置对应 ProviderRouter，应抛出明确错误，而不是静默回退 legacy。

### 3.4 `source="baostock"`

`source="baostock"` -> 显式 ProviderRouter 路径

```python
from src.datahub import DataHub

hub = DataHub(enable_bar_provider_router=False)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="baostock",
)

hub.close()
```

含义：

1. `source="baostock"` 是显式 source。
2. 该路径应进入 BaoStockBarProvider。
3. 如果未配置 BaoStock ProviderRouter，应抛出明确错误。
4. 不应静默回退到 legacy。

---

## 4. AkShare 与 auto 降级链

当前设计中：

- AkShareBarProvider 已经可以作为独立 Provider 使用。
- `source="akshare"` 已经支持显式调用。
- 但 AkShare 不默认加入 `source="auto"` 降级链。

原因：

1. AkShare 是真实在线数据源，存在网络波动。
2. 默认加入 auto 降级链可能改变历史 `source="auto"` 行为。
3. `source="auto"` 应保持可控、可灰度、可回退。
4. 是否加入 AkShare 应由 provider_order 显式决定。

示例配置逻辑：

```
provider_order = ["existing", "baostock", "akshare"]
```

说明：

只有当 provider_order 显式包含 akshare 时，AkShare 才进入 auto 健康路由链。

---

## 5. 推荐使用方式

### 5.1 保持历史行为

```python
hub = DataHub(enable_bar_provider_router=False)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="auto",
)
```

适合：

1. 日常使用；
2. 稳定回归；
3. 不希望改变历史链路的场景。

### 5.2 显式使用 AkShare

```python
hub = DataHub(enable_bar_provider_router=False)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="akshare",
)
```

适合：

1. 用户明确希望使用 AkShare；
2. AkShare Provider 单独验收；
3. 在线 smoke 验证。

### 5.3 显式使用 BaoStock

```python
hub = DataHub(enable_bar_provider_router=False)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="baostock",
)
```

适合：

1. 用户明确希望使用 BaoStock；
2. BaoStock Provider 单独验收；
3. 多源 ProviderRouter 对比验证。

### 5.4 启用 auto 健康路由

```python
hub = DataHub(enable_bar_provider_router=True)

df = hub.get_bars(
    "000001.SZ",
    "1d",
    "2024-01-01",
    "2024-01-31",
    source="auto",
)
```

适合：

1. 灰度验证 ProviderRouter；
2. 多 Provider 自动降级；
3. 生产切换前的阶段性验证。

---

## 6. 离线与在线验收

### 6.1 离线验收

离线验收不应访问 AkShare、BaoStock 或任何真实在线接口。

命令：

```powershell
python scripts\validate_datahub_checkpoint.py --mode offline
```

应包含：

1. pytest 离线回归；
2. compileall src tests。

不应包含：

1. AkShare online smoke；
2. BaoStock online smoke；
3. slow_integration；
4. 真实网络请求。

### 6.2 在线验收

在线验收用于真实 Provider smoke 和非 slow integration。

命令：

```powershell
python scripts\validate_datahub_checkpoint.py --mode online
```

可包含：

1. AkShare ProviderRouter online smoke；
2. integration and not slow_integration。

说明：

在线接口可能因网络波动、远端服务关闭连接、超时等原因短暂不可用。这类瞬时错误应 skip，而不是破坏离线回归。

### 6.3 慢速在线验收

命令：

```powershell
python scripts\validate_datahub_checkpoint.py --mode slow-online
```

适合：

1. 全量 online integration；
2. AKShare industry 在线全量质量测试；
3. BaoStock 在线验收；
4. 发布前人工确认。

### 6.4 全量验收

命令：

```powershell
python scripts\validate_datahub_checkpoint.py --mode all
```

说明：

该模式会依次运行 offline、online、slow-online。耗时较长，且依赖网络状态。日常开发不建议频繁运行。

---

## 7. 测试设计边界

### 7.1 离线测试

离线测试应使用 fake provider 或 fake router。

正确做法：

1. 注入 fake bar_provider_router；
2. 验证 source 是否正确传入；
3. 验证 DataHub 是否进入 ProviderRouter；
4. 不访问真实 AkShare / BaoStock。

错误做法：

1. 在普通 pytest regression 中调用真实 AkShare；
2. 在 offline checkpoint 中执行 online smoke；
3. 让网络波动导致离线回归失败。

### 7.2 在线测试

在线测试应具备以下特征：

1. 使用 integration 或 slow_integration marker；
2. 通过环境变量显式开启；
3. 网络瞬断时 skip；
4. 不影响 offline checkpoint。

建议环境变量：

```
DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE=1
DATAHUB_RUN_BAOSTOCK_ONLINE=1
RUN_SLOW_INTEGRATION=1
```

---

## 8. 常见问题

### 8.1 为什么 `source="auto"` 默认不走 ProviderRouter？

因为 DataHub 需要保持历史默认行为稳定。

```
source="auto" + enable_bar_provider_router=False -> legacy 链路
```

只有显式设置：

```
enable_bar_provider_router=True
```

才允许 ProviderRouter 接管 `source="auto"`。

### 8.2 为什么 `source="akshare"` 在 flag 关闭时仍走 ProviderRouter？

因为 `source="akshare"` 是用户显式指定的数据源。

- `source="auto"` 是自动选择；
- `source="akshare"` 是明确选择。

因此 `enable_bar_provider_router=False` 只表示不让 ProviderRouter 接管 `source="auto"`，不表示禁用所有显式 Provider source。

### 8.3 为什么 AkShare 不默认加入 auto 降级链？

因为 AkShare 是在线 Provider，默认加入 auto 可能导致：

1. 网络波动影响默认 `source="auto"`；
2. 历史结果发生变化；
3. 离线回归不稳定；
4. 用户未显式选择却触发新数据源。

因此 AkShare 应通过 provider_order 显式加入。

### 8.4 离线检查点为什么不能包含 AkShare 烟雾？

因为 AkShare smoke 会真实访问网络。

offline checkpoint 的目标是：

不依赖网络、不依赖外部接口、稳定可重复。

AkShare smoke 应放在：

online / slow-online

而不是：

offline

---

## 9. 当前推荐命令

| 场景 | 命令 |
|------|------|
| 日常开发 | `python scripts/validate_datahub_checkpoint.py --mode offline` |
| 手动在线 smoke | `python scripts/validate_datahub_checkpoint.py --mode online` |
| 发布前完整验收 | `python scripts/validate_datahub_checkpoint.py --mode all` |

---

## 10. 阶段结论

当前 ProviderRouter 阶段的稳定边界为：

1. `source="auto"` 默认保持 legacy。
2. `source="auto"` 只有在 `enable_bar_provider_router=True` 时才进入 ProviderRouter。
3. `source="akshare"` 显式进入 AkShareBarProvider。
4. `source="baostock"` 显式进入 BaoStockBarProvider。
5. AkShare 不默认加入 auto 降级链。
6. offline checkpoint 完全离线。
7. online smoke 与 slow online integration 独立隔离。

该边界可以作为后续继续推进多源行情 Provider 化、生产灰度切换和数据源 fallback 设计的基础。
