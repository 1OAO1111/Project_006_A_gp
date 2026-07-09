# DataHub V1

DataHub V1 是一个面向 A 股量化研究的数据层项目，目标是把行情数据源、交易日历、股票主数据、行业板块、日线缓存、质量检查、复权处理和批量运维封装到统一入口中。策略层优先通过 `DataHub` 或 CLI 使用数据能力，避免直接依赖 AkShare、BaoStock、TDX 等外部接口。

当前版本已经完成第一版可用型数据层收口，Daily Bars 专项链路已具备研究级和基础生产化能力。

---

## 1. 当前能力总览

| 能力 | 当前状态 | 说明 |
|---|---:|---|
| DataHub 统一入口 | 已完成 | `src/datahub.py` 提供统一 API |
| 多数据源适配 | 已接入 | 包含 AkShare、BaoStock、Tushare、TDX、QStock 等适配目录 |
| ProviderRouter | 已接入 | 支持显式 source 与健康路由灰度能力 |
| StockMaster | 已接入 | 股票主数据服务、存储和在线 smoke 测试已存在 |
| TradeCalendar | 已接入 | 交易日历、迁移、审计、灰度和切换检查已存在 |
| Daily Bars 原始日线 | 已完成 | 单票更新、批量更新、增量更新、本地 SQLite 存储 |
| Daily Bars 质量检查 | 已完成 | 支持必需列、空值、重复键、OHLC、日期范围和 expected trade dates 检查 |
| Daily Bars 复权 | 已完成 | 支持 `none` / `qfq` / `hfq`，成交量和成交额不复权 |
| Daily Bars 生产化批量更新 | 已完成 | 支持批次切分、失败隔离、重试、限速、dry-run 和 JSON 报告 |
| Repair Audit Reader | 已完成 | 支持 repair audit 报告读取、最近报告定位和历史汇总 |
| Final Checkpoint | 已完成 | 支持最终能力检查和 Markdown 运维指南生成 |
| 测试分层 | 已完成 | offline / online / slow-online 三层验收 |

---

## 2. 项目结构

```text
DataHub_V1/
├── src/                         # 核心源码
│   ├── datahub.py                # DataHub 统一入口
│   ├── daily_bar_cli.py          # Daily Bars CLI
│   ├── daily_bar_service.py      # Daily Bars 服务层
│   ├── daily_bar_store.py        # Daily Bars SQLite 存储层
│   ├── daily_bar_adjustment.py   # qfq / hfq 复权处理
│   ├── daily_bar_batch_update.py # 生产化批量更新编排
│   ├── daily_bar_ops_checklist.py# 最终 checkpoint 与运维指南
│   ├── daily_bar_repair_audit_reader.py
│   ├── providers/                # Bar Provider 与 ProviderRouter
│   └── sources/                  # AkShare / BaoStock / Tushare / TDX 等数据源适配
├── tests/                        # 单元测试与分层测试
├── scripts/                      # smoke、checkpoint、文档生成脚本
├── docs/                         # 专项说明文档
├── reports/                      # 运行报告输出目录
├── data/                         # 本地数据目录
├── requirements.txt              # Python 依赖
├── pytest.ini                    # pytest marker 配置
└── README.md
```

建议不要提交以下运行产物：

```text
.venv/
__pycache__/
.pypytest_cache/
.mypy_cache/
data/*.sqlite
data/*.db
data/*.duckdb
reports/*.json
reports/*.csv
reports/*.md
```

---

## 3. 安装与初始化

### 3.1 创建虚拟环境

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Linux / macOS：

```bash
python -m venv .venv
source .venv/bin/activate
```

### 3.2 安装依赖

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

当前 `requirements.txt` 包含：

```text
pandas
numpy
pyarrow
duckdb
pytest
python-dotenv
akshare
baostock
tushare
tdxpy==0.2.7
mootdx==0.11.7
```

### 3.3 配置环境变量

项目支持 `.env`。在线数据源 smoke 需要显式开启环境变量，避免普通离线测试误触真实网络。

常用在线测试开关：

```powershell
$env:DATAHUB_RUN_AKSHARE_BAR_ONLINE="1"
$env:DATAHUB_RUN_AKSHARE_STOCK_MASTER_ONLINE="1"
$env:DATAHUB_RUN_BAOSTOCK_ONLINE="1"
$env:DATAHUB_RUN_BAOSTOCK_TRADE_CALENDAR_ONLINE="1"
```

关闭示例：

```powershell
Remove-Item Env:DATAHUB_RUN_AKSHARE_BAR_ONLINE
Remove-Item Env:DATAHUB_RUN_AKSHARE_STOCK_MASTER_ONLINE
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_ONLINE
Remove-Item Env:DATAHUB_RUN_BAOSTOCK_TRADE_CALENDAR_ONLINE
```

---

## 4. 快速开始：Python API

```python
from src.datahub import DataHub

hub = DataHub()

try:
    df = hub.update_daily_bars(
        symbol="000001.SZ",
        start="2024-01-01",
        end="2024-12-31",
        adjustflag="3",
    )
    print(df.head())
finally:
    hub.close()
```

读取本地已存日线：

```python
from src.datahub import DataHub

hub = DataHub()

try:
    df = hub.load_daily_bars(
        symbol="000001.SZ",
        start="2024-01-01",
        end="2024-12-31",
        adjustflag="3",
    )
    print(df.head())
finally:
    hub.close()
```

批量更新：

```python
from src.datahub import DataHub

hub = DataHub()

try:
    report = hub.batch_update_daily_bars(
        symbols=["000001.SZ", "600000.SH"],
        start_date="2024-01-01",
        end_date="2024-12-31",
        batch_size=100,
        max_retries=2,
        retry_backoff_seconds=1,
        rate_limit_seconds=2,
        report_json="reports/daily_bar_batch_update_2024.json",
    )
    print(report)
finally:
    hub.close()
```

生成复权行情：

```python
from src.datahub import DataHub

hub = DataHub()

try:
    raw = hub.load_daily_bars(
        symbol="000001.SZ",
        start="2024-01-01",
        end="2024-12-31",
    )
    qfq = hub.adjust_daily_bars(raw, adjust="qfq", keep_raw=True)
    hfq = hub.adjust_daily_bars(raw, adjust="hfq", keep_raw=True)
finally:
    hub.close()
```

---

## 5. Daily Bars CLI

查看 CLI 总览：

```powershell
python -m src.daily_bar_cli --help
```

当前 `src.daily_bar_cli` 暴露以下命令：

```text
batch-update-daily-bars
daily-bars-final-checkpoint
update-daily-bars
update-daily-bars-batch
check-daily-bars-quality
list-repair-reports
show-repair-report
summarize-repair-reports
adjust-daily-bars
build-adjust-factors
check-adjustment-quality
```

### 5.1 单票更新

```powershell
python -m src.daily_bar_cli update-daily-bars `
  --symbol 000001.SZ `
  --start 2024-01-01 `
  --end 2024-12-31
```

增量更新：

```powershell
python -m src.daily_bar_cli update-daily-bars `
  --symbol 000001.SZ `
  --incremental `
  --start-if-empty 2024-01-01
```

### 5.2 原有批量更新入口

```powershell
python -m src.daily_bar_cli update-daily-bars-batch `
  --symbols 000001.SZ 600000.SH `
  --start 2024-01-01 `
  --end 2024-12-31
```

使用股票文件：

```powershell
python -m src.daily_bar_cli update-daily-bars-batch `
  --symbols-file symbols.txt `
  --start 2024-01-01 `
  --end 2024-12-31
```

### 5.3 生产化批量更新入口

```powershell
python -m src.daily_bar_cli batch-update-daily-bars `
  --symbols-file symbols.txt `
  --start-date 2024-01-01 `
  --end-date 2024-12-31 `
  --batch-size 100 `
  --max-retries 2 `
  --retry-backoff-seconds 1 `
  --rate-limit-seconds 2 `
  --report-json reports\daily_bar_batch_update_2024.json
```

直接传股票列表：

```powershell
python -m src.daily_bar_cli batch-update-daily-bars `
  --symbols 000001.SZ,000002.SZ,600000.SH `
  --start-date 2024-01-01 `
  --end-date 2024-12-31 `
  --batch-size 100
```

dry-run 预演：

```powershell
python -m src.daily_bar_cli batch-update-daily-bars `
  --symbols-file symbols.txt `
  --start-date 2024-01-01 `
  --end-date 2024-12-31 `
  --dry-run
```

### 5.4 本地质量检查

```powershell
python -m src.daily_bar_cli check-daily-bars-quality `
  --symbol 000001.SZ `
  --start 2024-01-01 `
  --end 2024-12-31
```

指定 expected trade dates：

```powershell
python -m src.daily_bar_cli check-daily-bars-quality `
  --symbol 000001.SZ `
  --start 2024-01-01 `
  --end 2024-01-31 `
  --expected-trade-dates-file expected_trade_dates.txt
```

### 5.5 构建复权因子

```powershell
python -m src.daily_bar_cli build-adjust-factors `
  --symbol 000001.SZ `
  --start-date 2024-01-01 `
  --end-date 2024-12-31
```

### 5.6 生成复权行情

```powershell
python -m src.daily_bar_cli adjust-daily-bars `
  --symbol 000001.SZ `
  --start-date 2024-01-01 `
  --end-date 2024-12-31 `
  --adjust qfq `
  --keep-raw
```

输出 CSV：

```powershell
python -m src.daily_bar_cli adjust-daily-bars `
  --symbol 000001.SZ `
  --start-date 2024-01-01 `
  --end-date 2024-12-31 `
  --adjust hfq `
  --format csv
```

### 5.7 检查复权质量

```powershell
python -m src.daily_bar_cli check-adjustment-quality `
  --symbol 000001.SZ `
  --start-date 2024-01-01 `
  --end-date 2024-12-31 `
  --adjust qfq
```

### 5.8 修复审计报告读取

列出报告：

```powershell
python -m src.daily_bar_cli list-repair-reports `
  --report-dir reports `
  --limit 10
```

查看指定报告：

```powershell
python -m src.daily_bar_cli show-repair-report `
  --path reports\repair_2024.json
```

查看最近报告：

```powershell
python -m src.daily_bar_cli show-repair-report `
  --report-dir reports `
  --latest
```

汇总历史报告：

```powershell
python -m src.daily_bar_cli summarize-repair-reports `
  --report-dir reports `
  --limit 20
```

### 5.9 最终 checkpoint

```powershell
python -m src.daily_bar_cli daily-bars-final-checkpoint `
  --report-json reports\daily_bars_final_checkpoint.json `
  --report-md reports\daily_bars_ops_guide.md
```

---

## 6. 推荐日常运维流程

```text
1. 准备 symbols.txt 股票列表
2. 用 batch-update-daily-bars 执行批量更新，开启 report-json
3. 用 check-daily-bars-quality 抽查重点股票或异常股票
4. 用 build-adjust-factors / adjust-daily-bars 生成研究使用的 qfq / hfq 行情
5. 用 check-adjustment-quality 检查复权因子质量
6. 用 summarize-repair-reports 汇总已有 repair audit 报告
7. 用 daily-bars-final-checkpoint 生成最终能力检查和运维指南
8. 用 scripts/validate_datahub_checkpoint.py --mode offline 做离线回归
```

示例 `symbols.txt`：

```text
000001.SZ
000002.SZ
600000.SH
600519.SH
```

---

## 7. ProviderRouter 使用边界

ProviderRouter 用于多行情 Provider 的显式路由和健康路由灰度。

当前行为边界：

```text
source="auto" + enable_bar_provider_router=False -> legacy 链路
source="auto" + enable_bar_provider_router=True  -> ProviderRouter 健康路由链
source="akshare"                                  -> 显式 AkShareBarProvider 路径
source="baostock"                                 -> 显式 BaoStockBarProvider 路径
```

示例：

```python
from src.datahub import DataHub

hub = DataHub(enable_bar_provider_router=True)

try:
    df = hub.get_bars(
        symbol="000001.SZ",
        freq="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )
finally:
    hub.close()
```

详细说明见：

```text
docs/provider_router.md
docs/testing.md
docs/daily_bars.md
```

---

## 8. 测试与验收

### 8.1 日常离线回归

```powershell
python scripts\validate_datahub_checkpoint.py --mode offline
```

等价于：

```powershell
python -m pytest tests -v -m "not integration and not slow_integration"
python -m compileall src tests
```

### 8.2 在线 smoke

```powershell
python scripts\validate_datahub_checkpoint.py --mode online
```

online 模式会显式开启在线数据源 smoke，包括 AkShare、BaoStock、TradeCalendar、StockMaster 和普通 integration 测试。

### 8.3 慢速在线验收

```powershell
python scripts\validate_datahub_checkpoint.py --mode slow-online
```

### 8.4 发布前完整验收

```powershell
python scripts\validate_datahub_checkpoint.py --mode all
```

---

## 9. 常见问题

### 9.1 `ModuleNotFoundError: No module named 'duckdb'`

先安装依赖：

```powershell
python -m pip install -r requirements.txt
```

### 9.2 online 测试被跳过

online smoke 默认不联网。需要显式设置对应环境变量，例如：

```powershell
$env:DATAHUB_RUN_BAOSTOCK_ONLINE="1"
python scripts\validate_datahub_checkpoint.py --mode online
```

### 9.3 BaoStock / AkShare 网络失败

真实在线接口可能出现超时、断连、远端不可用。普通开发优先跑 offline checkpoint；online 只用于接口可用性验证。

### 9.4 `daily-bars-final-checkpoint` 返回 failed

优先检查：

```text
1. 是否已安装 requirements.txt
2. 是否能 import src.datahub
3. src.daily_bar_batch_update 是否存在
4. src.daily_bar_adjustment 是否存在
5. src.daily_bar_repair_audit_reader 是否存在
6. src.daily_bar_cli 是否能正常 import
```

### 9.5 复权行情是否会调整 volume / amount

不会。当前复权模块只调整 open / high / low / close / preclose 等价格列，`volume` 和 `amount` 保持原始口径。

---

## 10. 当前边界与后续计划

当前版本已经适合作为第一版可用型数据层收口版本。后续建议按以下顺序推进：

```text
25.27 发布打包 / console_scripts
25.28 多数据源 fallback 生产化
25.29 配置文件与运行环境标准化
25.30 更完整的端到端生产验收
```

短期不建议继续无序新增功能。优先保证：

```text
1. README 命令真实可执行
2. offline checkpoint 稳定通过
3. 关键 CLI 有 smoke 测试覆盖
4. 运行报告路径和命名统一
5. 数据库和大体积报告不进入 Git
```

---

## 11. 版本状态

```text
数据层第一版可用型：已收口
Daily Bars 专项链路：已收口
下一阶段：发布打包与多数据源 fallback
```
