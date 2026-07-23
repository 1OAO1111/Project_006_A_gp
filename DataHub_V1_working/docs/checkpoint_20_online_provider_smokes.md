# Checkpoint 20: ProviderRouter Online Smoke 完善

> **目标：** 完善 DataHub ProviderRouter 的真实在线 smoke 验证，并建立明确的离线、在线测试边界。
> **日期：** 2026-06-30

---

## 核心要求

1. online smoke 默认不联网；
2. 必须通过环境变量显式开启；
3. offline checkpoint 不运行真实在线 smoke；
4. online checkpoint 按固定顺序运行；
5. 真实网络异常可以 skip；
6. 脚本错误、路由错误和参数适配错误必须失败。

---

## 完成内容

### 1. AkShare ProviderRouter online smoke

- **脚本：** scripts/smoke_datahub_akshare_provider_router.py
- **环境变量：** DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
- **默认运行：** python scripts\smoke_datahub_akshare_provider_router.py
- **未设置时输出：** SKIPPED: set DATAHUB_RUN_AKSHARE_BAR_ONLINE=1 to run AkShare ProviderRouter online smoke.

### 2. BaoStock ProviderRouter online smoke

- **脚本：** scripts/smoke_datahub_baostock_provider_router.py
- **环境变量：** DATAHUB_RUN_BAOSTOCK_ONLINE=1
- **默认运行：** python scripts\smoke_datahub_baostock_provider_router.py
- **未设置时输出：** SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 to run BaoStock ProviderRouter online smoke.

真实联网成功时验证：

1. source="baostock" 进入 ProviderRouter 路径；
2. 已配置的 router 确实被调用；
3. BaoStock provider 返回非空 DataFrame；
4. 返回结果包含 source 列；
5. source 的唯一值为 baostock。

一次成功验收结果：

`
rows: 22
columns: ['symbol', 'datetime', 'open', 'high', 'low', 'close', 'volume', 'amount', 'source']
router calls: [{'symbol': '000001.SZ', 'frequency': '1d', 'start': '2024-01-01', 'end': '2024-01-31', 'adjust': 'none'}]
source: baostock
`

---

## Online checkpoint contract

运行命令：

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

固定步骤顺序：

1. DataHub AkShare ProviderRouter online smoke
2. DataHub BaoStock ProviderRouter online smoke
3. online integration tests

online checkpoint 会设置：

- DATAHUB_RUN_AKSHARE_BAR_ONLINE=1
- DATAHUB_RUN_BAOSTOCK_ONLINE=1

普通 online integration tests：

`powershell
python -m pytest tests -v -m "integration and not slow_integration"
`

slow_integration 不属于普通 online 模式。

---

## Offline checkpoint boundary

运行命令：

`powershell
python scripts\validate_datahub_checkpoint.py --mode offline
`

offline 模式不得运行：

- scripts/smoke_datahub_akshare_provider_router.py
- scripts/smoke_datahub_baostock_provider_router.py

因此，离线回归不依赖：

1. AkShare 服务状态；
2. BaoStock 登录状态；
3. 外部网络连接；
4. 第三方远端接口可用性。

---

## Skip 与 Failure 边界

**允许作为临时在线异常跳过的情况：**

- connection reset
- connection aborted
- read timeout
- network timeout
- remote endpoint temporarily unavailable
- login failed

**下列情况不得作为网络异常跳过：**

- ProviderRouter 未配置
- 错误的方法调用签名
- 错误的 request 参数适配
- 缺少必要请求参数
- 脚本 SyntaxError
- 返回结果缺少 source 列
- source 值不符合预期
- router 没有被调用

这些情况必须使 smoke 失败，以暴露代码缺陷。

---

## 测试保护

### Checkpoint 配置测试

	ests/test_validate_datahub_checkpoint.py

主要保护：

1. online steps 数量；
2. online steps 固定顺序；
3. AkShare 和 BaoStock 环境变量完整性；
4. online 模式不包含 slow_integration；
5. all 模式中的步骤顺序。

### Online smoke gating 测试

	ests/test_smoke_provider_router_online_gating.py

主要保护：

1. 两个 smoke 默认返回 0；
2. 两个 smoke 默认输出 SKIPPED；
3. 默认状态下不触发真实在线请求；
4. 环境变量名称与脚本约定一致。

---

## 验收命令

### Smoke 默认 gating

`powershell
python scripts\smoke_datahub_akshare_provider_router.py
python scripts\smoke_datahub_baostock_provider_router.py
`

### Gating 单测

`powershell
python -m pytest tests\test_smoke_provider_router_online_gating.py -v
`

### Checkpoint 配置测试

`powershell
python -m pytest tests\test_validate_datahub_checkpoint.py -v
`

### Offline checkpoint

`powershell
python scripts\validate_datahub_checkpoint.py --mode offline
`

### Online checkpoint

`powershell
python scripts\validate_datahub_checkpoint.py --mode online
`

已确认一次 online checkpoint 完整通过：

- AkShare ProviderRouter online smoke: PASS，远端不可用时按真实网络异常 skip
- BaoStock ProviderRouter online smoke: PASS，返回 22 行数据
- online integration tests: 17 passed
- mode=online: ALL PASS

---


## Shared smoke helper

Checkpoint 21.3 将 AkShare 与 BaoStock online smoke 的公共逻辑抽取到：

`	ext
scripts/smoke_provider_router_utils.py
`

公共 helper 提供：

1. is_transient_online_error(exc)
2. print_and_validate_provider_router_result(df, expected_source=..., smoke_name=...)

is_transient_online_error() 会检查异常本身以及包装异常链中的：

- __cause__
- __context__

因此可以识别 requests / urllib3 / http.client 包装后的在线异常，例如：

- RemoteDisconnected
- ProtocolError
- Connection aborted
- Remote end closed connection without response

这保证 AkShare 远端临时断连时，online smoke 可以输出：

`
SKIPPED: AkShare online endpoint temporarily unavailable: ...
`

并让 checkpoint step 以 PASS 结束。

但公共 helper 不会吞掉内部代码错误。以下错误仍必须导致 smoke 失败：

- ProviderRouter 未配置
- source 注册缺失
- 参数适配错误
- source 列缺失
- source 值错误
- 空 DataFrame
- 脚本语法错误

相关测试：

	ests/test_smoke_provider_router_online_gating.py

当前覆盖：

1. AkShare smoke 默认 skip；
2. BaoStock smoke 默认 skip；
3. BaoStock smoke 不再使用临时 SingleBaoStockRouter；
4. RemoteDisconnected 可识别为 transient online error；
5. 包装后的 ProtocolError / cause chain 可识别为 transient online error。

## 阶段结论

Checkpoint 20 完成后，DataHub 已具备明确的 ProviderRouter 在线 smoke 验证体系：

1. AkShare 和 BaoStock 都有独立 online smoke；
2. 默认执行安全，不会意外联网；
3. offline 与 online 测试边界明确；
4. online steps 顺序和环境变量由测试保护；
5. 网络异常与内部代码错误能够正确区分；
6. BaoStock 的 ProviderRouter 调用链已经经过真实在线数据验证。

