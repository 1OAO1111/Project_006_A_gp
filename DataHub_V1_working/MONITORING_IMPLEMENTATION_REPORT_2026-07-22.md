# DataHub V1 归档监控实现报告

日期：2026-07-22

## 已实现

- 归档告警事件模型与状态映射；
- 本地总表和月度 JSONL 告警记录；
- 可注入 Session 的可选 Webhook 通知；
- 通知器错误隔离和 URL 脱敏；
- 失败后恢复通知与原子状态文件；
- 损坏状态文件备份恢复；
- 最近运行、成功率和失败详情的离线 HTML 看板；
- `dashboard_data.json` 和 `index.html` 原子覆盖；
- 独立看板构建 CLI；
- 每日归档 CLI 的告警、看板和跳过参数接入；
- `.env`、`.env.example` 和 README 配置说明；
- 监控专项单元测试。

## 未改变

- Provider HTTP 查询；
- 分钟缓存和增量算法；
- Storage 分区格式；
- `DataHub.get_bars()` 主链路；
- checkpoint、结果 JSONL 和归档退出码；
- free-stockdb 成交量转换。

## 验证

专项测试覆盖告警映射、Webhook 隔离、恢复通知、状态损坏恢复、看板容错、
HTML 转义、原子写入、CLI 参数和主退出码保持。

## 本环境测试结果

- 监控及归档编排相关测试：88 passed；
- 在排除因缺少 `duckdb`、`pyarrow` 无法运行的文件后：435 passed，7 skipped；
- 全量收集阶段有 20 个测试文件因缺少上述依赖中止；
- 可收集测试中另有 16 项因缺少 Parquet/DuckDB 运行依赖失败；
- 这些失败均发生在依赖导入或 pandas Parquet 引擎选择阶段，不是本次监控代码断言失败。

在安装完整 `requirements.txt` 的 Windows 虚拟环境中应重新执行：

```powershell
python -m pytest -q
```
