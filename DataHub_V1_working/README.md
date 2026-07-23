# DataHub V1

> Release Candidate 1.0.2rc1?2026-07-23?????????????????validate-only ????????????CI ??????????????????wheel ??? CLI --help ?????????????????????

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
├── .env.example                  # 可移动的运行配置示例
└── ../Data/                      # 同级运行时数据目录（不进入代码包）
├── requirements.txt              # Python 依赖
├── pytest.ini                    # pytest marker 配置
└── README.md
```

建议不要提交以下运行产物：

```text
.venv/
__pycache__/
.pytest_cache/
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

## 10. ?????????

??????? Release Candidate ???????????wheel ??? CLI --help ????
?????????pyproject.toml == wheel filename == METADATA??????

- ???? ProviderRouter ??? fallback
- ?? 1m ??????Windows Task Scheduler?
- ??????? HTML ??
- ????????? validate-only ????
- ?????????release_check?
- ??? CI ????.github/workflows/ci.yml?

???????

`	ext
1. README ???????
2. offline checkpoint ????
3. ?? CLI ? smoke ????
4. ???????????
5. ???????????? Git
`

---

## 11. ????

`	ext
?????????????
Daily Bars ????????
Release Candidate ???????????wheel ??? CLI --help ????
?????????pyproject.toml == wheel filename == METADATA?
?????Windows ???????????
`

## 12. 每日 1m 生产归档

### 12.1 目录约定

代码目录与运行时数据目录采用同级布局：

```text
<workspace>/
├── DataHub_V1_working/          # 纯净代码、配置和测试
└── Data/                        # 缓存、free-stockdb、状态和日志
    ├── free-stockdb-dist/
    │   └── stockdb/
    │       ├── stockdb.exe
    │       └── data/
    ├── processed/
    └── archive_state/
```

项目 `.env` 使用相对路径，因此从其他工作目录手动运行或由 Windows
Task Scheduler 运行时，路径仍统一相对于项目根目录解析。

主要配置：

```dotenv
DATAHUB_DATA_DIR=../Data
DATAHUB_ARCHIVE_STATE_DIR=../Data/archive_state
FREE_STOCKDB_BASE_URL=http://127.0.0.1:7899
FREE_STOCKDB_VOLUME_MULTIPLIER=1.0
FREE_STOCKDB_WORKDIR=../Data/free-stockdb-dist/stockdb
FREE_STOCKDB_EXE=../Data/free-stockdb-dist/stockdb/stockdb.exe
DAILY_ARCHIVE_SYMBOLS_FILE=config/archive_symbols.txt
TRADING_CALENDAR_FILE=config/trading_calendar.csv
DAILY_ARCHIVE_LOG_DIR=../Data/archive_state/logs
```

`FREE_STOCKDB_VOLUME_MULTIPLIER=1.0` 已通过 `amount / volume` 与成交价格
数量级对照验证。free-stockdb 返回的 volume 已是股数，不需要乘以 100。

### 12.2 手动运行

```powershell
python -m scripts.run_daily_archive `
  --trade-date 2026-07-17 `
  --symbols-file config/archive_symbols.txt `
  --source auto
```

默认执行顺序：

```text
检查或启动 free-stockdb
→ 判断交易日
→ 检查分钟数据是否至少更新至 14:55
→ 调用 DailyMinuteArchiveService
→ 写 checkpoint、JSONL 和 run_summary.json
```

服务已由用户手动启动时，编排器不会重复启动，也不会在任务结束时停止该服务。
只有本次任务自行启动的进程，且显式传入下列参数时才会停止：

```powershell
--stop-provider-after-run
```

跳过自动启动，仅使用当前已运行服务：

```powershell
python -m scripts.run_daily_archive `
  --trade-date 2026-07-17 `
  --skip-provider-start
```

仅用于诊断的守卫跳过参数：

```text
--skip-trading-day-guard
--skip-readiness-check
```

生产计划任务不建议使用这两个参数。

### 12.3 交易日守卫

可将格式示例复制为正式配置：

```powershell
Copy-Item `
  config/trading_calendar.example.csv `
  config/trading_calendar.csv
```

格式：

```csv
date,is_trading_day
2026-01-01,false
2026-01-05,true
```

示例文件仅展示格式，不是完整官方交易日历。判断优先级为：

1. `trading_calendar.csv` 中的明确记录；
2. 周六、周日直接判为非交易日；
3. 未配置的工作日通过本地 free-stockdb 探测。

工作日探测全部为空时返回 `trading_day_unknown`，不会静默当成休市，
因为空数据也可能表示本地数据库尚未同步。

### 12.4 退出码

| 退出码 | 状态 | 含义 |
|---:|---|---|
| 0 | `success` / `skipped_non_trading_day` | 成功，或确认是非交易日 |
| 1 | `partial_failure` | 部分股票失败，其他股票已继续处理 |
| 2 | `task_failed` | 参数、文件、代码或其他任务级异常 |
| 3 | `provider_failed` | free-stockdb 无法启动或健康检查失败 |
| 4 | `trading_day_unknown` | 工作日状态无法可靠确认 |
| 5 | `data_not_ready` | 数据为空或尚未更新至 14:55 附近 |

每次运行生成：

```text
../Data/archive_state/YYYY-MM-DD/run_summary.json
../Data/archive_state/YYYY-MM-DD/runs/run_YYYYMMDD_HHMMSS.json
../Data/archive_state/logs/provider/*.stdout.log
../Data/archive_state/logs/provider/*.stderr.log
```

### 12.5 安装 Windows 计划任务

```powershell
powershell -ExecutionPolicy Bypass -File `
  scripts/install_daily_archive_task.ps1 `
  -ProjectRoot "D:\Workspace\Projects\Project_006_A_gp\DataHub_V1_working" `
  -PythonExe "D:\Path\To\.venv\Scripts\python.exe" `
  -RunTime "18:00"
```

任务默认：

- 周一至周五执行；
- 错过时间后尽快补跑；
- 同一任务正在运行时忽略新的重复实例；
- 最长运行 4 小时；
- 使用当前 Windows 用户，不保存密码；
- 不默认申请最高权限。

卸载任务：

```powershell
powershell -ExecutionPolicy Bypass -File `
  scripts/uninstall_daily_archive_task.ps1
```

卸载只删除计划任务，不删除代码、缓存、归档状态，也不会停止用户手动启动的
free-stockdb 服务。

## 13. 每日归档告警与离线状态看板

每日归档 CLI 在主任务结束后会执行两个互相隔离的监控步骤：

```text
归档结果
→ 本地 JSONL 告警（非成功任务）
→ 可选 Webhook 告警
→ 更新离线 HTML 看板
→ 输出主任务 JSON 和 monitoring 字段
```

告警或看板构建失败只会写入 `monitoring.monitoring_errors` 及本地错误记录，
不会改变归档任务原有退出码 `0` 至 `5`。

### 13.1 配置

在 `.env` 中可配置：

```dotenv
DAILY_ARCHIVE_ALERT_DIR=../Data/archive_state/alerts
DAILY_ARCHIVE_ALERT_WEBHOOK_URL=
DAILY_ARCHIVE_ALERT_WEBHOOK_TIMEOUT=5
DAILY_ARCHIVE_DASHBOARD_DIR=../Data/archive_state/dashboard
DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS=30
DAILY_ARCHIVE_ALERT_ON_SUCCESS=false
```

`DAILY_ARCHIVE_ALERT_WEBHOOK_URL` 为空时不会创建 Webhook 客户端，也不会发送
任何网络请求。Webhook 地址可能包含令牌，不应提交到 Git，也不会写入告警日志、
看板或运行摘要。

### 13.2 本地告警文件

非成功任务会追加写入：

```text
../Data/archive_state/alerts/alerts.jsonl
../Data/archive_state/alerts/YYYY-MM.jsonl
```

通知器自身失败会写入：

```text
../Data/archive_state/alerts/notifier_errors.jsonl
```

恢复状态保存在：

```text
../Data/archive_state/alerts/alert_state.json
```

当上一次有效任务为失败状态、下一次任务恢复为 `success` 时，只生成一次
`recovered` 通知。连续成功不会重复通知；`skipped_non_trading_day` 不会清除
之前的失败状态。

### 13.3 离线看板

每日归档任务默认自动重建：

```text
../Data/archive_state/dashboard/index.html
../Data/archive_state/dashboard/dashboard_data.json
```

`index.html` 是完全离线的静态页面，不依赖服务器、CDN 或外部 JavaScript。
在 Windows 资源管理器中双击即可打开。

单独刷新看板：

```powershell
python -m scripts.build_archive_dashboard
```

指定目录和展示天数：

```powershell
python -m scripts.build_archive_dashboard `
  --state-dir "..\Data\archive_state" `
  --dashboard-dir "..\Data\archive_state\dashboard" `
  --recent-days 60
```

单个损坏的运行摘要会被跳过并记录到：

```text
../Data/archive_state/dashboard/dashboard_build_errors.jsonl
```

### 13.4 临时跳过监控

仅跳过告警：

```powershell
python -m scripts.run_daily_archive --skip-alerts
```

仅跳过看板：

```powershell
python -m scripts.run_daily_archive --skip-dashboard
```

Windows 计划任务继续调用同一个 `scripts.run_daily_archive` 入口，因此默认会在
每次运行后自动更新告警状态和离线看板，无需修改计划任务脚本。

---

## 14. ??????

### 14.1 ??

`powershell
# ?????
python -m scripts.sync_trading_calendar

# ???????
python -m scripts.sync_trading_calendar --validate-only

# ????
python -m scripts.sync_trading_calendar 
  --start-date 2020-01-01 
  --end-date 2027-12-31 
  --source baostock 
  --output config\trading_calendar.csv
`

### 14.2 ?????

????? > ?????.env? > ??????

??????

| ?? | ??? | ?? |
|---|---|---|
| TRADING_CALENDAR_AUTO_SYNC | true | ????????? |
| TRADING_CALENDAR_SYNC_SOURCE | auto | ????auto/baostock? |
| TRADING_CALENDAR_SYNC_START | 2020-01-01 | ?????? |
| TRADING_CALENDAR_FUTURE_DAYS | 370 | ???? |
| TRADING_CALENDAR_MAX_AGE_DAYS | 7 | ????????? |
| TRADING_CALENDAR_SYNC_TIMEOUT | 20 | ????? |

### 14.3 Lock ????

- ????????config/trading_calendar.sync.lock
- ??? PID??????? ownership token
- ????>30 ???????
- ??/????????
- ?? lock_path ????????

### 14.4 validate-only ??

--validate-only ?? JSON????

- ??????date/trade_date, is_trading_day?
- ????????
- ?????
- ????????
- ?????????
- ????
- ?????first_date, last_date?

---

## 15. ????

### 15.1 ????

`powershell
python -m scripts.release_check
`

????????? -> compileall -> offline pytest -> wheel ?? -> wheel ?? -> ?? smoke -> JSON ?????????????????

### 15.2 Console Scripts

?? wheel ????

`	ext
datahub-daily-bars          # Daily Bars CLI
datahub-run-daily-archive   # ????
datahub-sync-trading-calendar # ??????
datahub-build-archive-dashboard # ????
datahub-validate-checkpoint # Checkpoint ??
`

### 15.3 Wheel ??

`powershell
pip install dist\datahub_v1-1.0.2-py3-none-any.whl
`

???????????????

---

## 16. ????

- **????**???????????????CI ????
- **?? smoke**?????? DATAHUB_RUN_*_ONLINE=1 ????
- **????**????????????????? CI ???

---

## 17. Windows ??????

- [ ] ????????????????
- [ ] ??????? 0-5 ????
- [ ] ?? JSONL ? Webhook ????
- [ ] ???? HTML ?????
- [ ] free-stockdb ??/????
- [ ] ???????
- [ ] validate-only ?????? JSON