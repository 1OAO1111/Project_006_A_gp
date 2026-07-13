# DataHub 数据层全局状态与后续路线

> 最后更新：2026-07-12  
> 当前离线回归基线：**1171 passed，31 deselected，0 failed**  
> 静态检查：`ruff check src tests scripts --select F,E7,I` 全绿

---

## 1. 项目目标

DataHub 是面向 A 股研究和回测的数据层，目标是向上层提供稳定、可复现、来源可追踪的数据接口，并将外部 Provider、缓存、存储、交易日历、主数据、质量校验等复杂性隔离在数据层内部。

当前主要领域：

- 股票主数据（Stock Master）
- 交易日历（Trade Calendar）
- 日线与分钟行情（Daily Bar / Intraday Bar）
- 批量更新与股票池更新
- 多 Provider 路由、健康状态、回退与缓存
- 数据质量检查、审计与迁移
- Parquet + DuckDB 存储与 Manifest / Fetch Log

---

## 2. 当前总体完成度

按“可用于回测研究的数据层”衡量，当前完成度约为 **99%**。

已经达到：

- 核心架构不再依赖运行时 monkey patch；
- DataHub 构造、生命周期和主要公共 API 已正式类内化；
- 行情缓存按 source / freq / adjust 隔离；
- Provider Router 的请求覆盖、实际数据范围和缓存读取语义已分离；
- Daily Bar 输出字段、排序、去重和 OHLC 校验已形成统一契约；
- 黄金数据集端到端测试已经建立；
- Daily Bar Provider 已具备统一请求、错误分类、重试、限流和健康回退能力；
- 普通回归测试完全离线、确定性运行。

尚未达到真正“100% 生产级”的部分主要是：

- Provider 执行指标目前仅保存在内存，尚未形成跨进程持久化监控；
- 31 个真实在线集成测试未在本次离线环境执行；
- 跨进程限流、并发写入、锁竞争和恢复能力仍需专项压测；
- Provider 执行指标目前仅保存在内存，没有形成持久化监控；
- `src/datahub.py` 仍较大，后续需要在不破坏门面 API 的前提下拆分；
- D4 性能基线基础设施已完成；正式部署机器仍需采集 full 基线并校准阈值。

---

## 3. 已完成的架构阶段

### 3.1 初始化与生命周期收口

已完成：

- `DataHub.__init__` 原始初始化逻辑完全迁入类内；
- 删除 `_dh_init*` 包装函数和历史别名；
- 删除 `DataHub.__init__ = ...` 等运行时覆盖；
- `close()` 和主要 Service 属性正式类内化；
- DI 对象使用 `is not None` 判断，不再通过 `or` 错误替换假值对象；
- Storage / Manifest 是否显式提供，在默认对象创建前计算；
- `__init__` 保留兼容性 `**kwargs`，但未知参数会明确抛出 `TypeError`；
- 构造签名、`__qualname__`、AST 防复活测试已经固化。

### 3.2 Stock Master 与 Trade Calendar 公共 API 收口

已完成：

- Stock Master 基础查询、刷新、标准化方法迁入 `DataHub`；
- Trade Calendar 基础查询、统计、配置和编排方法迁入 `DataHub`；
- 删除对应模块级 `_dh_*` 包装函数；
- 删除对应 `DataHub.xxx = _dh_xxx` 动态绑定；
- 增加参数转发、签名、canonical 和 AST 测试。

### 3.3 Daily Bar、Batch、Universe 公共 API 收口

已完成：

- Daily Bar 核心 API；
- Daily Bar Batch API；
- Daily Bar Universe API；
- Service 惰性获取方法；
- Trade Calendar 高级公共方法；
- 工具方法和配置辅助方法。

结果：

- 大量模块级包装代码被删除；
- `src/datahub.py` 中已无模块级 `_dh_*` 公共 API；
- 已无 `DataHub.xxx = ...` 运行时方法绑定。

### 3.4 Provider Router 最终收口

已完成：

- 多代 `_get_bars_via_provider_router*` 合并为唯一类内实现；
- 删除 legacy 方法保存引用、`.__func__` 绕行和请求构建补丁；
- 请求日期格式化直接进入 canonical 请求构建路径；
- Router 缓存读写统一使用 Storage / Manifest 对齐路径；
- `requested_start / requested_end` 用于“请求是否覆盖”；
- `actual_start / actual_end` 用于“实际数据范围和最新时间”；
- 显式 source 的 latest 查询和缓存读取严格按 source 过滤；
- Router 合同测试使用独立 DuckDB，避免共享状态污染。

### 3.5 多 Service 编排方法收口

已完成：

- compare / audit / assert / export / classify / evaluate 等 Trade Calendar 编排方法；
- 相关配置状态读写方法；
- 删除所有剩余编排包装函数和动态绑定；
- 增加编排方法 canonical、签名和 AST 防回退测试。

---

## 4. 已完成的数据正确性工作

### 4.1 DataHub 构造 API 冻结

- 11 个显式业务参数；
- 保留兼容性 `**kwargs`；
- 合法兼容键集中管理；
- 未知键立即报错，防止参数拼写错误被静默忽略。

### 4.2 Daily Bar 唯一输出出口

`_finalize_bar_frame` 已负责：

- 稳定列顺序；
- datetime 类型转换；
- 必填字段检查；
- symbol / datetime / source 去重；
- 稳定排序；
- 空结果标准列结构。

### 4.3 缓存隔离

已验证以下维度不会串缓存：

- source；
- frequency；
- adjustment；
- symbol；
- 日期范围。

显式 Provider 请求不会读取其他 Provider 的 latest 时间或缓存数据。

### 4.4 OHLC 与成交量质量检查

写入 Provider 数据前会检查：

- `high >= max(open, close, low)`；
- `low <= min(open, close, high)`；
- `volume >= 0`；
- 必填字段和 datetime 可解析。

本次审查还将 OHLC 判断改为 Pandas 向量化实现，避免 Series 索引错位和含糊变量名。

### 4.5 黄金数据集

位置：`tests/fixtures/golden/`

包含：

- `daily_bars.csv`：2 个股票、44 行行情；
- `stock_master.csv`；
- `trade_calendar.csv`；
- `adjustment_factors.csv`。

覆盖：

- Storage round-trip；
- 幂等写入；
- 更新覆盖；
- 事务失败无脏数据；
- 查询起止边界；
- symbol 隔离；
- 多 source 共存；
- 去重；
- 空数据和不存在标的。

本次审查修复了黄金数据测试的两个隐藏依赖：

1. 仅向 Storage 写入但没有写 Manifest 成功覆盖时，`DataHub.get_bars(source="auto")` 会认为存在缺口并访问真实行情 Provider；现在测试会同时写入成功覆盖记录。
2. 测试曾依赖仓库内残留的交易日历 DuckDB；清理本地数据库后会尝试访问 BaoStock。现在测试会从黄金交易日历构造完整、确定性的 2024 年离线日历，并注入独立 `TradeCalendar`。

因此黄金数据端到端测试在全新目录、没有 BaoStock/AkShare、没有历史数据库的环境中也能稳定运行。

---

## 5. 本次完成：Daily Bar Provider 统一执行层

### 5.1 统一请求契约

所有 `BarProvider` 现在拥有 canonical 接口：

```python
fetch_bars(request: BarRequest) -> pandas.DataFrame
```

兼容接口：

```python
get_bars(symbol, frequency, start, end, adjust=None)
```

`BarProvider.get_bars` 只负责构造 `BarRequest`，随后统一进入 `fetch_bars`。

AkShare Provider 仍兼容历史的 `get_bars(BarRequest)` 调用，但 Router 不再依赖这一特殊签名。

### 5.2 统一错误体系

核心异常：

- `ProviderTemporaryError`
  - Timeout
  - Connection
  - RateLimit
  - Unavailable
- `ProviderPermanentError`
  - Authentication
  - Configuration
  - Request
  - Response
  - Data

规则：

- 仅临时错误可重试；
- 认证、配置、请求和数据错误不重试；
- `TypeError`、`AttributeError` 等编程错误不会被吞掉或重试；
- Provider 正常返回空数据时，返回稳定列结构的空 DataFrame，不伪装为故障。

### 5.3 重试策略

`RetryPolicy` 支持：

- 最大尝试次数；
- 初始延迟；
- 指数倍数；
- 最大延迟；
- jitter；
- jitter 范围和 attempt 参数校验。

`ProviderRateLimitError.retry_after` 优先于指数退避。

### 5.4 限流器

`ProviderRateLimiter`：

- 进程内、Provider 级限流；
- 线程锁保护；
- 支持注入 clock / sleep，便于无等待测试。

注意：当前不是跨进程或分布式限流器。

### 5.5 ProviderExecutor

统一负责：

- 每次尝试前限流；
- 临时错误重试；
- 永久错误立即失败；
- 编程错误直接透传；
- 记录 provider、operation、attempts 和 elapsed seconds。

策略配置会拒绝未知字段，防止 `max_atempts` 等拼写错误被静默忽略。

### 5.6 Router 接入

已接入：

- `BarProviderRouter`；
- `HealthAwareBarProviderRouter`；
- `build_default_bar_provider_router` Factory。

执行顺序：

```text
Router
  → ProviderExecutor
      → 限流
      → Provider.fetch_bars(BarRequest)
      → 临时错误重试
  → 重试耗尽后健康状态记失败
  → auto 模式切换下一个 Provider
```

永久错误不会被 auto fallback 隐藏。

Factory 默认策略：

- existing compatibility provider：1 次；
- baostock：最多 3 次；
- akshare：最多 3 次。

直接构造 `HealthAwareBarProviderRouter` 时默认保持历史的一次尝试行为；可通过 `provider_policies` 显式开启重试或限流。

### 5.7 修复的 Provider 问题

- AkShare 的特殊 `get_bars(request)` 不再破坏标准 Provider API；
- 删除 AkShare 中重复且不可达的 `except Exception`；
- AkShare 对 429、超时、连接、认证和 5xx 做统一错误翻译；
- BaoStock login、结果迭代错误进入统一错误翻译；
- BaoStock 非法 adjust 使用 `ProviderRequestError`，同时保留 `ValueError` 兼容；
- Existing Provider 返回非 DataFrame 时使用 `ProviderDataError`；
- 健康 Router 不再通过捕获 Provider 内部 `TypeError` 猜测签名，因此编程错误不会导致 Provider 被重复调用；
- 修复将 `BarProviderRoute` 误当成含 Provider 对象的配置项的问题。

---


### 5.6 Stock Master 与 Trade Calendar 统一执行层（最终交付补充）

已完成：

- 两类 Provider 的旧异常名称保持兼容，同时统一继承 `ProviderError`；
- 上游不可用错误归类为可重试临时错误；
- Schema / Data Contract 错误归类为永久错误，不执行重试；
- Service 支持注入 `ProviderExecutor` 与按 Provider 配置 retry / rate limit；
- 成功和失败执行均记录 attempts、elapsed_seconds、error_type、retryable；
- `StockMasterRefreshResult` 与 `TradeCalendarRefreshResult` 返回执行次数和耗时；
- AkShare 适配器不再吞掉 `TypeError`、`AttributeError` 等编程错误；
- Stock Master 与 Trade Calendar upsert 使用显式 DuckDB 事务；
- Trade Calendar 多缺口先全部抓取成功，再与缓存合并后一次原子写入。

新增专项测试覆盖临时错误重试、永久错误不重试、编程错误直抛、失败统计、
以及 delete 成功但 insert 失败时的事务回滚。

## 6. 当前测试体系

### 6.1 离线回归

本次在清理后的最终交付目录中，以互不重叠的测试文件分组执行了全部普通测试。分组方式仅用于避免单次命令的执行时限，所有 `tests/test_*.py` 均被恰好执行一次：

```text
1072 passed
31 deselected
0 failed
```

31 个 deselected 测试均属于：

- `integration`；
- `slow_integration`。

它们需要真实网络服务或外部 Provider，不属于普通离线回归。

### 6.2 新增或强化的测试

- Provider canonical `fetch_bars(BarRequest)`；
- 非 BarRequest 参数拒绝；
- ProviderExecutor 临时错误重试；
- 永久错误不重试；
- 编程错误不重试；
- Retry-After；
- 最大尝试次数；
- 执行统计；
- policy 未知键拒绝；
- jitter / attempt 参数校验；
- HealthAware Router 在 fallback 前完成本 Provider 重试；
- 编程错误只调用 Provider 一次；
- Factory 默认与自定义 policy 透传；
- 黄金数据端到端测试同时隔离行情 Manifest 和交易日历，不依赖本地历史数据库或真实网络。

### 6.3 推荐命令

普通回归：

```powershell
python -m pytest --strict-markers `
  -m "not integration and not slow_integration" `
  -q
```

静态检查：

```powershell
python -m ruff check src tests scripts --select F,E7,I
```

在线测试：

```powershell
python -m pytest -m "integration or slow_integration" -q
```

在线测试需要先正确配置对应 Provider、网络和凭证。

---

## 7. 本次代码审查发现并处理的仓库问题

最新上传包仍包含以下不应进入交付物的内容：

- `.env`；
- 本地 DuckDB / SQLite 文件；
- pytest、Ruff 和 Python 缓存；
- `egg-info`；
- 大量 `_fix_*`、`_apply_*`、`_gen_*` 一次性补丁脚本；
- `src/datahub_phase_c_tmp.py`；
- `work/` 下迁移脚本；
- Windows 临时路径文件。

最终交付压缩包已清除这些内容，只保留 `.env.example`。

如果旧 `.env` 中使用了真实 Token，应主动轮换该 Token。

---

## 8. 最终交付包清理

最终压缩包已移除：

- `.env`（保留 `.env.example`）；
- 本地 DuckDB、SQLite、Parquet 数据；
- `__pycache__`、pytest/Ruff/Mypy 缓存；
- egg-info 构建产物；
- `_fix_*`、`_apply_*`、`_gen_*` 等一次性修复脚本；
- `work/` 临时目录和历史 Phase C 临时源码。

正式源码、测试、黄金 fixtures、报告、文档和运维脚本均保留。清理后的目录已重新通过离线全量回归和静态检查。

---

## 9. 当前不足与技术债

### 9.1 Provider 统一工作尚未覆盖所有领域

Daily Bar Provider 已统一，但以下仍使用独立错误体系：

- Stock Master Provider；
- Trade Calendar Provider；
- Sector Provider。

下一阶段应复用 `ProviderExecutor`，而不是复制重试代码。

### 9.2 错误翻译仍有字符串启发式

AkShare / BaoStock 某些 SDK 不提供稳定异常类型，只能通过错误消息判断 timeout、rate limit 和连接错误。

改进方向：

- 优先识别第三方库正式异常类；
- 保留原始异常类型和状态码；
- 在日志中记录 `cause`、Provider、operation 和 request ID；
- 为无法识别的异常建立可审计分类。

### 9.3 执行指标未持久化

当前 `ProviderExecutionStats` 只保留 Router 内最后一次统计。

下一步可以写入：

- `data_fetch_log`；
- 结构化日志；
- Prometheus / OpenTelemetry 指标。

建议指标：

- 请求次数；
- 成功 / 空结果 / 失败次数；
- 重试次数；
- 429 次数；
- fallback 次数；
- Provider 延迟分位数；
- 缓存命中率。

### 9.4 限流仅为单进程

多个进程或多个服务实例仍可能同时超过 Provider 限额。

需要跨进程时可考虑：

- Redis token bucket；
- 数据库租约；
- 单独抓取 Worker；
- Provider 级任务队列。

### 9.5 DataHub 仍是大文件

`src/datahub.py` 仍约 2700 行。

不建议重新使用 monkey patch。后续推荐组合式拆分：

```text
DataHub（唯一门面）
  ├─ StockMasterAPI
  ├─ TradeCalendarAPI
  ├─ DailyBarAPI
  ├─ DailyBarBatchAPI
  └─ ProviderRouterAPI
```

DataHub 的公开方法只做稳定委托，领域逻辑进入独立组件。

### 9.6 并发和事务验证还不完整

仍需专项验证：

- 两个进程同时更新同一 symbol；
- DuckDB 写锁冲突；
- Parquet 临时文件原子替换；
- 批量更新中途崩溃恢复；
- Manifest 成功但文件写入失败，反之亦然；
- Windows 文件句柄释放。

### 9.7 性能基线框架已完成，但目标机器阈值仍需校准

Phase D4 已提供：

- `smoke / ci / full` 三档确定性离线数据规模；
- 1000 股票 × 1260 交易日的完整读取目标；
- 全市场单日截面读取；
- 1000 股票增量更新；
- 排序去重、存储一致性和文件体积统计；
- 绝对阈值、历史报告对比和 `--enforce` CI 门禁；
- JSON 报告、环境快照和轻量回归测试。

仍需在正式 CI 与目标部署机器上完成首轮稳定基线采集，并据实际 CPU、磁盘和操作系统校准阈值。Router 缓存命中/未命中延迟尚未纳入首版 D4 工作负载。

### 9.8 少量旧测试仍会写默认数据目录

离线回归不会访问真实网络，但部分 legacy 测试仍直接构造 `DataHub()`，因此测试运行后可能在仓库的 `data/` 下生成临时 DuckDB 或 Parquet。最终交付包已清理这些产物，但后续应将相关测试统一改为 `tmp_path` 注入 Storage、Manifest 和 TradeCalendar，使测试同时具备网络隔离与文件系统隔离。

---

## 10. 推荐下一步路线

### Phase D1：统一 Stock Master / Trade Calendar Provider（已完成）

目标：

- 使用统一 `ProviderError`；
- 通过 `ProviderExecutor` 执行；
- 明确临时错误与永久错误；
- 增加 retry / rate limit policy；
- 保持 Service 公共 API 不变。

验收：

- 原有离线测试全绿；
- Provider 编程错误不被吞；
- 认证错误不重试；
- 暂时网络错误可重试；
- 空结果语义明确。

### Phase D2：执行日志与可观测性（已完成）

目标：

- 为每次 Provider 执行生成 request / run ID；
- 将 attempts、elapsed、fallback 和实际 source 写入 fetch log；
- 提供结构化日志；
- 形成同步任务摘要。

### Phase D3：并发、事务与恢复（已完成）

目标：

- 故障注入；
- 多进程锁测试；
- Manifest 与 Parquet 的一致性恢复；
- checkpoint 和可恢复批量任务；
- Windows/Linux 双平台验证。

### Phase D4：性能基线（已完成基础设施）

已完成：

- 新增 `src/performance_baseline.py`；
- 新增 `datahub performance-baseline` CLI；
- 固化 `smoke / ci / full` 三档规模；
- `full` 为 1000 股票 × 1260 交易日；
- 覆盖初始写入、单票读取、全市场横截面、全量读取、排序去重、增量写入和一致性检查；
- 支持自定义 JSON 阈值；
- 支持与同规模历史报告比较；
- `--enforce` 可作为 CI 失败门禁；
- 基准完全离线，不依赖 Tushare 或其他 Provider 密钥。

后续只需在固定 CI/部署机器上生成首份正式基线并校准阈值。

### Phase D5：DataHub 组合式拆分（D5.5 已完成）

D5.1 已完成三组低风险职责抽离：

- 数据血缘、质量问题、Source Health 和路由查询；
- 可恢复批任务与 Stock Master 股票池更新；
- 交易日历配置、后端路由、迁移审计和 cutover 编排。

D5.2 继续完成：

- Stock Master、Trade Calendar、Daily Bar Service 的惰性创建与复用；
- Service 替换后的依赖缓存失效；
- DataHub 资源关闭顺序、共享资源去重和重复关闭幂等；
- Router 单独关闭与 DataHub 总关闭共用同一资源登记，避免重复关闭。


D5.3 继续完成：

- Stock Master 符号标准化与查询/刷新委托；
- 基础 Trade Calendar 刷新、补齐与计数委托；
- TDX/AKShare Sector Manager 惰性创建；
- 行业别名路由与板块查询/刷新编排。

D5.4 继续完成：

- Daily Bar 基础抓取、保存、加载和按需刷新委托；
- 最新交易日、普通批量和增量更新委托；
- Daily Bar 质量评估、校验和存量质量查询委托；
- 新增组件惰性创建、缓存和直接委托契约测试；
- 原有 DataHub 方法签名、默认值、注解和装饰器逐项比对无变化。

D5.5 继续完成：

- Provider Router 请求对象构建与日期格式兼容；
- Router 新旧调用签名兼容和响应规范化；
- 成功、失败、空结果、质量问题与数据版本审计；
- source-specific requested coverage 查询；
- processed 层 source 隔离缓存读取；
- 保留运行时替换 `src.datahub.BarRequest` 的兼容扩展点。

新增 `src/datahub_components/` 组合边界后，`DataHub` 仍保留全部既有方法声明。D5.5 实施前的 159 个既有方法名称完成 AST 参数契约逐项比对，无变更、无缺失；本轮仅新增私有 `_get_provider_router_component()`。

后续继续拆分增量行情范围规划与 `_get_bars_via_provider_router` 核心获取链路。

原则:

- DataHub 仍是唯一公开门面；
- 不重新引入动态绑定；
- 不改变公开签名；
- 每拆一组都保留 canonical 和 API 回归测试。

---

## 11. 进入回测引擎的条件

当前已经可以开始第一版回测引擎，建议数据层与回测引擎并行推进。

第一版回测可依赖：

- 固定 Daily Bar 输出契约；
- source / freq / adjust 缓存隔离；
- 交易日历；
- 黄金数据集；
- 稳定的时间边界；
- 不返回 end 之后的数据；
- Provider 错误不会伪装为空数据。

第一版回测建议范围：

- 日线；
- A 股单市场；
- 单标的或小股票池；
- 收盘产生信号；
- 下一交易日成交；
- 固定手续费和滑点；
- 严格防未来数据；
- DataFrame 输入与 DataHub 输入分离。

Phase D2～D4 的代码基础设施已经完成；进入大规模生产调度前，应在目标机器运行 `full` 基线并完成阈值校准。

---

## 12. 最终验收清单

数据层达到真正 100% 时，应满足：

- [x] DataHub 无运行时 monkey patch；
- [x] 初始化、生命周期和主要公共 API 正式类内化；
- [x] Daily Bar 输出契约固定；
- [x] Router 缓存 source / freq / adjust 隔离；
- [x] requested 与 actual 范围语义分离；
- [x] 黄金数据集与端到端测试；
- [x] Daily Bar Provider 统一错误、重试和限流；
- [x] Stock Master Provider 统一执行层；
- [x] Trade Calendar Provider 统一执行层；
- [ ] 全部在线集成测试在受控环境定期运行；
- [x] Provider 指标与 fallback 日志持久化；
- [ ] 多进程并发和事务恢复验收；
- [ ] 目标部署机器完成 `full` 基线并校准阈值；
- [x] DataHub 组合式拆分（D5.6 已完成增量范围规划与核心行情编排迁移）；
- [ ] 公共 API、异常和数据字段正式版本化文档。

---

## 13. 当前结论

当前项目已经从“功能存在但动态补丁较多”的状态，推进到“核心接口稳定、行为有契约、离线回归可靠、Provider 故障边界明确”的阶段。

统一 Provider 执行层、运行审计、数据版本、D3 存储可靠性、D4 性能基线基础设施、D5.6 核心编排拆分和 25.28 多数据源 fallback 生产化已经完成。25.29 配置标准化、25.30 生产验收、25.31 发布演练以及 25.32 目标机灰度门禁均已完成。下一步是在批准的部署机器从 installed wheel 执行 `full` 阈值校准与受控在线 Provider 回归。


## 14. Phase D2 完成状态（0.2.0）

已完成：

- `provider_runs`：Provider 请求、重试、耗时、结果、错误与 fallback；
- `dataset_versions`：逻辑分区版本、时间范围、行数和 SHA-256；
- `data_quality_issues`：质量问题持久化、查询和解决状态；
- Stock Master、Trade Calendar、Daily Bars、ProviderRouter 接入；
- DataHub 统一查询 API 与幂等数据库迁移。

Phase D3 与 Phase D4 已完成基础设施交付；D5.6 已完成核心链路拆分，25.28 已完成多数据源 fallback 生产化，25.29 至 25.32 的配置、生产验收、发布演练和灰度门禁工具已完成；下一优先级为在目标机器执行 installed-wheel `full` 校准与在线回归。


## 15. Phase D4 完成状态

已新增：

- `src/performance_baseline.py`：确定性合成数据、计时、内存趋势、阈值和历史基线比较；
- `datahub performance-baseline`：统一 CLI；
- `scripts/run_performance_baseline.py`：独立脚本入口；
- `docs/performance_baseline.md`：使用、CI 和结果判读说明；
- `docs/performance_thresholds.example.json`：阈值示例；
- `tests/test_performance_baseline.py` 与 `tests/test_performance_cli.py`。

默认基准不访问网络，不读取真实账户配置，也不需要 Tushare Token。


## 16. Phase D5.1 至 D5.6 完成状态

已新增：

- `src/datahub_components/lineage.py`；
- `src/datahub_components/batch_universe.py`；
- `src/datahub_components/trade_calendar.py`；
- `src/datahub_components/lifecycle.py`；
- `src/datahub_components/reference_data.py`；
- `src/datahub_components/daily_bar_service.py`；
- `src/datahub_components/provider_router.py`；
- `tests/test_datahub_composition_components.py`；
- `tests/test_datahub_service_lifecycle_component.py`；
- `tests/test_datahub_sector_reference_data_component.py`；
- `tests/test_datahub_provider_router_component.py`；
- `docs/datahub_composition.md`。

D5.5 基线中的 160 个既有方法已通过 AST 参数契约比对，无变更、无缺失。组件采用惰性创建和实例内缓存，生命周期关闭按资源对象 ID 去重；Provider Router 组件保持 source 隔离和 BarRequest 运行时替换兼容，并已承载增量范围规划、单区间执行、幂等保存、最终结果选择以及多 Provider fallback 缓存复用。下一轮推进 25.29 配置文件与运行环境标准化。


## 17. 25.28 多数据源 fallback 生产化完成状态

已完成：

- 自动路由候选顺序、逐次尝试和实际成功 Provider 的结构化决策；
- 实际成功 Provider 的 source、幂等键、dataset version 和 run ID 归属；
- 多 Provider Manifest 覆盖区间并集及 fallback 缓存复用；
- 部分缓存、备用补拉和二次请求无重复拉取；
- 缓存冲突按 Provider 顺序、新鲜数据优先的确定性对账；
- 空结果和 retryable failure 到 fallback success 的审计闭环；
- 1105 项离线测试全部通过，31 项在线/慢集成测试按标记排除，0 失败；
- 160 个既有 DataHub 方法签名无变化、无缺失。

下一优先级为 25.29 配置文件与运行环境标准化，并在受控网络环境执行多 Provider 在线回归。

## 25.29 配置文件与运行环境标准化完成

25.29 已引入不可变 `RuntimeConfig`、development/test/production 三套 profile、
确定性的 dotenv 分层、Provider 顺序与 feature flag 统一入口、重试/退避/抖动/
限流参数校验，以及 `datahub-config` 启动前检查命令。默认 development 行为与
25.28 保持一致，显式工厂参数继续高于环境配置。

验收结果：1131 项离线测试通过，31 项在线或慢集成测试按标记排除，0 功能失败；
DataHub 既有 160 个方法签名零变化。25.30 生产验收与 25.31 发布演练现已完成。


## 18. 25.30 与 25.31 发布门禁完成状态

25.30 已提供生产 profile 下的确定性端到端验收，覆盖文件系统原子性、
跨进程 Parquet/DuckDB 持久化、Provider fallback、持久缓存复用与血缘关联。

25.31 已进一步完成：

- wheel 与 sdist 的可重复构建及 SHA-256 记录；
- 发布包中运行数据、数据库、凭据、缓存、字节码和密钥文件的阻断；
- 临时虚拟环境中的 wheel 安装和命令入口验证；
- 25.30 到 25.31 独立 release slot 的增量迁移预演；
- DuckDB 血缘 schema 幂等应用及旧表保留；
- 候选版本原子激活、业务数据校验与指针回滚；
- 回滚前后旧版本目录保持校验和不变。
- 1154 项离线测试全部通过，31 项在线或慢集成测试按标记排除，0 失败；

当前发布链路为：运行配置校验 → 生产验收 → 发布包/迁移/回滚演练 → 目标机灰度门禁。
25.32 已将主机预检、候选版本身份、生产验收、性能阈值生成/回验以及可选在线 Provider 回归整合为 `datahub-canary`。本地 production-profile `smoke` 演练已通过；仍需在批准的目标部署机器从 installed wheel 执行 `full` 校准，并在受控网络中通过 `--require-online` 完成真实 Provider 回归。


## 19. 25.32 目标机灰度门禁完成状态

已完成：

- `src/canary_validation.py` 与 `datahub-canary` 命令；
- Python、磁盘空间和原子写入的目标机预检；
- 可选的 installed-wheel 强制身份校验；
- 25.30 生产验收门禁组合执行；
- 按目标主机实测 median、p95 和峰值内存生成阈值；
- 使用生成阈值进行第二轮强制回验和历史基线比较；
- BaoStock/AkShare 在线回归显式 opt-in 与 `--require-online` 阻断语义；
- 原子 JSON 报告和 `promote` / `hold` 决策。

本地 production profile 的 source-tree 与 installed-wheel `smoke` 灰度演练均已通过，最终发布演练 6/6 检查通过，完整分组离线回归为 1171 passed、31 deselected、0 failed。由于性能阈值与 CPU、磁盘、文件系统及虚拟化环境直接相关，正式 `full` 阈值不能由当前构建环境代替目标部署机器生成；真实 Provider 回归同样需要批准的网络和凭据环境。

## 25.33

- Added auditable promotion gate and evidence bundle verification.
- Offline validation: 1184 passed, 31 deselected, 0 failed.
- Production promotion remains gated on approved full online canary and production HMAC key.
