# DataHub V1 每日 1m 生产归档自动化报告

日期：2026-07-22

## 完成内容

- 运行时路径改为项目同级 `../Data`，不再依赖本机写死绝对路径。
- `.env` 在读取配置前加载，相对路径统一以项目根目录解析。
- 新增 free-stockdb 安全进程管理：健康检查、自动启动、超时、日志和可控停止。
- 仅停止本次任务自行启动的进程，不扫描或终止用户手动启动的服务。
- 新增交易日守卫：日历文件优先、周末跳过、工作日本地数据探测。
- 新增数据就绪检查：至少一个探测股票更新至 14:55 后才开始批量归档。
- 新增每日总控、退出码、最新摘要和历史运行摘要。
- 新增 Windows Task Scheduler 安装与卸载脚本。
- 新增交易日历格式示例和 README 运维说明。
- `requests` 作为 free-stockdb Provider 的直接依赖写入依赖文件。

## 专项验证

```text
python -m py_compile ...                         通过
pytest -q 新增四个专项测试文件                  41 passed
python -m scripts.run_daily_archive --help       通过
```

当前执行环境未安装项目所需的 `duckdb` 和 `pyarrow`，因此没有在此环境重复执行原项目全量 551 项测试。新增代码未修改分钟缓存算法、Storage 分区格式或成交量转换逻辑。

## Windows 本机验收建议

```powershell
python -m pytest -q

python -m scripts.run_daily_archive `
  --trade-date 2026-07-17 `
  --symbols-file config/archive_symbols.txt `
  --source auto `
  --max-symbols 4
```

周末验证：

```powershell
python -m scripts.run_daily_archive `
  --trade-date 2026-07-18 `
  --symbols-file config/archive_symbols.txt
```

预期状态：`skipped_non_trading_day`，退出码 `0`。
