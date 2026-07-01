# DataHub 测试分层规范

本文档说明 DataHub_V1 当前测试分层、pytest marker 使用方式、在线环境变量、checkpoint 验收边界，以及 ProviderRouter 相关测试的推荐写法。

---

## 1. 总体原则

DataHub 测试分为三层：

```
offline
online
slow-online
```

核心边界：

1. offline 必须完全离线。
2. online 可以访问真实在线接口。
3. slow-online 用于耗时长、全量质量检查或发布前验收。
4. 普通 pytest 回归不能依赖 AkShare、BaoStock 或其他外部服务。
5. ProviderRouter 行为测试优先使用 fake router / fake provider。

---

## 2. offline 测试

### 2.1 定义

offline 是默认开发验收层。

它必须满足：

1. 不访问网络。
2. 不访问真实 AkShare 接口。
3. 不访问真实 BaoStock 接口。
4. 不依赖外部服务可用性。
5. 可以在无网络环境中稳定运行。

### 2.2 命令

```powershell
python scripts\validate_datahub_checkpoint.py --mode offline
```

等价于：

```powershell
python -m pytest tests -v -m "not integration and not slow_integration"
python -m compileall src tests
```

### 2.3 offline 允许包含

1. 普通单元测试。
2. mock provider 测试。
3. fake router 测试。
4. DataHub legacy 行为测试。
5. ProviderRouter 路由选择测试。
6. compileall 语法检查。

### 2.4 offline 禁止包含

1. 真实 AkShare 请求。
2. 真实 BaoStock 请求。
3. 真实 TDX 网络请求。
4. online smoke。
5. slow_integration。
6. 任何依赖远端服务状态的断言。

---

## 3. online 测试

### 3.1 定义

online 用于验证真实在线 Provider 是否能在当前网络环境下工作。

online 可以访问：

1. AkShare 真实接口。
2. BaoStock 真实接口。
3. 其他显式启用的在线数据源。

但 online 不应进入日常 offline checkpoint。

### 3.2 命令

```powershell
python scripts\validate_datahub_checkpoint.py --mode online
```

### 3.3 环境变量

online 测试必须通过环境变量显式开启。

当前建议使用：

```
DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE=1
DATAHUB_RUN_BAOSTOCK_ONLINE=1
```

### 3.4 online 允许包含

1. AkShare ProviderRouter online smoke。
2. BaoStock online smoke。
3. integration and not slow_integration。
4. 真实接口可用性检查。

### 3.5 online 网络异常处理

online 测试遇到以下问题时，可以 skip：

1. RemoteDisconnected
2. Connection reset
3. Read timed out
4. Max retries exceeded
5. temporarily unavailable
6. 远端接口短暂不可用

这类问题不应影响 offline checkpoint。

### 3.6 BaoStock ProviderRouter online smoke

脚本路径：

`	ext
scripts/smoke_datahub_baostock_provider_router.py
`

该脚本用于验证：

1. DataHub 可以通过 source="baostock" 进入 BaoStock ProviderRouter 路径。
2. 显式 source="baostock" 会调用已配置的 bar_provider_router。
3. BaoStockBarProvider 可以返回真实在线日线数据。
4. 返回结果包含 source="baostock"。
5. smoke 脚本可以确认 router 确实被调用。

该脚本默认不联网。

直接运行：

`powershell
python scripts\smoke_datahub_baostock_provider_router.py
`

预期输出：

`
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

如需真实联网验证：

`powershell
="1"
python scripts\smoke_datahub_baostock_provider_router.py
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
`

也可以通过 online checkpoint 运行：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

成功时会输出类似：

`
login success!
logout success!
rows: 22
columns: ['symbol', 'datetime', 'open', 'high', 'low', 'close', 'volume', 'amount', 'source']
router calls: [{'symbol': '000001.SZ', 'frequency': '1d', 'start': '2024-01-01', 'end': '2024-01-31', 'adjust': 'none'}]
source: baostock
`

注意：

1. BaoStock online smoke 不属于 offline checkpoint。
2. BaoStock online smoke 依赖真实网络、BaoStock 登录状态和远端接口状态。
3. timeout、connection reset、login failed 等真实在线异常可以 skip。
4. 脚本内部错误不能伪装成 skip。
5. offline checkpoint 不应触发真实 BaoStock 请求。

---


## Online checkpoint step contract

online 模式用于运行真实在线能力验证，但不包含 slow online 测试。

运行命令：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

当前固定步骤顺序为：

1. DataHub AkShare ProviderRouter online smoke
2. DataHub BaoStock ProviderRouter online smoke
3. online integration tests

对应脚本与测试范围：

1. scripts/smoke_datahub_akshare_provider_router.py
   - 验证 source="akshare" 的显式 ProviderRouter online smoke
   - 由 DATAHUB_RUN_AKSHARE_BAR_ONLINE=1 显式开启真实联网

2. scripts/smoke_datahub_baostock_provider_router.py
   - 验证 source="baostock" 的显式 ProviderRouter online smoke
   - 由 DATAHUB_RUN_BAOSTOCK_ONLINE=1 显式开启真实联网

3. pytest tests -v -m "integration and not slow_integration"
   - 运行普通 online integration tests
   - 不运行 slow_integration

环境变量约定：

online checkpoint 会为所有 online steps 设置：

- DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
- DATAHUB_RUN_BAOSTOCK_ONLINE=1

稳定性要求：

1. AkShare smoke 必须排在 BaoStock smoke 之前。
2. BaoStock smoke 必须排在 online integration tests 之前。
3. online integration tests 不应包含 slow_integration。
4. online smoke 的真实网络异常可以 skip。
5. online smoke 的脚本错误、路由配置错误、参数适配错误不应伪装成 skip。
6. offline checkpoint 不应运行任何真实在线 smoke。

相关测试：

- tests/test_validate_datahub_checkpoint.py
- tests/test_smoke_provider_router_online_gating.py

---

### ProviderRouter online smoke shared helpers

AkShare 与 BaoStock ProviderRouter online smoke 共享公共 helper：

`	ext
scripts/smoke_provider_router_utils.py
`

该 helper 负责：

1. 判断真实在线瞬时异常；
2. 打印 DataFrame 行数和列名；
3. 校验结果非空；
4. 校验结果包含 source 列；
5. 校验 source 唯一值符合预期。

两个 online smoke 仍保持独立入口：

- scripts/smoke_datahub_akshare_provider_router.py
- scripts/smoke_datahub_baostock_provider_router.py

默认运行时仍然不联网：

`powershell
python scripts\smoke_datahub_akshare_provider_router.py
python scripts\smoke_datahub_baostock_provider_router.py
`

预期输出：

`
SKIPPED: set DATAHUB_RUN_AKSHARE_BAR_ONLINE=1 to run AkShare ProviderRouter online smoke.
SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.
`

真实联网由 online checkpoint 显式开启：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

online smoke 允许将以下真实在线瞬时异常转为 skip：

- connection aborted
- connection reset
- remote disconnected
- RemoteDisconnected
- ProtocolError
- Remote end closed connection without response
- read timeout
- max retries exceeded
- temporarily unavailable
- login failed
- network timeout

下列问题不得被转为 skip，必须失败暴露：

- 脚本 SyntaxError
- ProviderRouter 未配置
- source 未注册
- 错误的方法调用签名
- request 参数适配错误
- 返回 DataFrame 为空
- 返回结果缺少 source 列
- source 值不符合预期

## 4. slow-online 测试## 4. slow-online 测试## 4. slow-online 测试

### 4.1 定义

slow-online 用于耗时较长或覆盖范围较大的在线验收。

适合：

1. AKShare industry 全量质量检查。
2. BaoStock 在线完整检查。
3. 发布前人工验收。
4. 较慢、较重、较依赖网络状态的测试。

### 4.2 命令

```powershell
python scripts\validate_datahub_checkpoint.py --mode slow-online
```

### 4.3 环境变量

```
DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE=1
DATAHUB_RUN_BAOSTOCK_ONLINE=1
RUN_SLOW_INTEGRATION=1
```

### 4.4 slow-online 禁止进入日常回归

slow-online 不应被以下命令默认执行：

```powershell
python scripts\validate_datahub_checkpoint.py --mode offline
```

---

## 5. pytest marker 规范

### 5.1 普通离线测试

普通离线测试不需要 marker。

```python
def test_datahub_legacy_auto_uses_offline_path():
    ...
```

### 5.2 integration

真实在线接口测试必须标记：

```python
import pytest


@pytest.mark.integration
def test_akshare_online_smoke():
    ...
```

并通过环境变量控制：

```python
import os
import pytest


pytestmark = pytest.mark.integration


def test_akshare_online_smoke():
    if os.getenv("DATAHUB_RUN_AKSHARE_BAR_ONLINE") != "1":
        pytest.skip("set DATAHUB_RUN_AKSHARE_BAR_ONLINE=1 to run this test")
    ...
```

### 5.3 slow_integration

耗时长的在线测试必须标记：

```python
import pytest


@pytest.mark.slow_integration
def test_akshare_industry_online_full_quality():
    ...
```

并通过环境变量控制：

```python
import os
import pytest


pytestmark = pytest.mark.slow_integration


def test_akshare_industry_online_full_quality():
    if os.getenv("RUN_SLOW_INTEGRATION") != "1":
        pytest.skip("set RUN_SLOW_INTEGRATION=1 to run slow integration tests")
    ...
```

---

## 6. ProviderRouter 测试规范

### 6.1 路由行为测试必须离线

ProviderRouter 行为测试的目标通常是验证：

1. source 是否正确传入。
2. DataHub 是否进入 ProviderRouter。
3. 显式 source 是否绕过 legacy。
4. source="auto" 是否受 enable_bar_provider_router 控制。
5. provider_order 是否生效。
6. cooldown / health 状态是否影响 auto 路径。

这些测试不应该访问真实网络。

### 6.2 推荐使用 fake router

```python
import pandas as pd


class FakeBarProviderRouter:
    def __init__(self):
        self.calls = []

    def get_bars(self, *args, **kwargs):
        request = kwargs.get("request")
        source = kwargs.get("source")

        if request is None and args:
            request = args[0]

        self.calls.append({
            "request": request,
            "source": source,
        })

        symbol = getattr(request, "symbol", "000001.SZ")

        return pd.DataFrame([{
            "symbol": symbol,
            "datetime": pd.Timestamp("2024-01-02"),
            "open": 10.0,
            "high": 11.0,
            "low": 9.5,
            "close": 10.5,
            "volume": 1000.0,
            "amount": 10000.0,
            "source": source or "fake",
        }])
```

### 6.3 示例：显式 akshare 在 flag 关闭时仍走 router

```python
from src.datahub import DataHub


def test_explicit_akshare_source_uses_router_when_flag_disabled(tmp_path):
    router = FakeBarProviderRouter()

    hub = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=False,
    )

    try:
        df = hub.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="akshare",
        )
    finally:
        hub.close()

    assert not df.empty
    assert len(router.calls) == 1
    assert router.calls[0]["source"] == "akshare"
```

### 6.4 示例：auto 在 flag 关闭时保持 legacy

```python
from src.datahub import DataHub


def test_auto_source_keeps_legacy_when_router_flag_disabled(tmp_path):
    router = FakeBarProviderRouter()

    hub = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=False,
    )

    try:
        hub.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="auto",
        )
    finally:
        hub.close()

    assert router.calls == []
```

### 6.5 示例：auto 在 flag 开启时进入 router

```python
from src.datahub import DataHub


def test_auto_source_uses_router_when_router_flag_enabled(tmp_path):
    router = FakeBarProviderRouter()

    hub = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        df = hub.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="auto",
        )
    finally:
        hub.close()

    assert not df.empty
    assert len(router.calls) == 1
    assert router.calls[0]["source"] == "auto"
```

---

## 7. 环境变量速查

| 变量 | 用途 | 所属层 |
|------|------|--------|
| `DATAHUB_RUN_AKSHARE_BAR_ONLINE` | 开启 AkShare bar 在线 smoke | online |
| `DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE` | 开启 AkShare industry 在线测试 | slow-online |
| `DATAHUB_RUN_BAOSTOCK_ONLINE` | 开启 BaoStock 在线 smoke | online / slow-online |
| `RUN_SLOW_INTEGRATION` | 开启 slow_integration 测试 | slow-online |

---

## 8. 变更记录

| 日期 | 修改内容 | 修改人 |
|------|----------|--------|
| 2026-06-29 | 初始版本，基于当前测试分层实践 | Codex |
