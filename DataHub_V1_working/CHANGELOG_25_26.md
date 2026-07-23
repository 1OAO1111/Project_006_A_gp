# 25.26 全局 README 与 CLI 收口补丁

## 新增 / 更新

1. 更新 `README.md`
   - 重写全局项目说明
   - 补充安装、依赖、快速开始、DataHub API、Daily Bars CLI、复权、批量更新、最终 checkpoint、测试分层和后续计划
   - README 只保留当前 `src.daily_bar_cli` 实际暴露的命令，避免文档中出现不可执行命令

2. 更新 `src/daily_bar_cli.py`
   - 修复 `batch-update-daily-bars` 和 `daily-bars-final-checkpoint` 已注册 argparse 子命令但未接入 `main()` 分发的问题
   - `main()` 在发现 `args.func` 时直接执行 handler，避免落入 `run_command()` 后返回 `unknown command`
   - `batch-update-daily-bars --dry-run` 不再提前 import `DataHub`，可以在缺少在线/数据库依赖时先完成 dry-run 预演
   - 补充异常输出，避免 handler 静默返回 1

3. 更新 `src/daily_bar_ops_checklist.py`
   - 修正运维命令清单，只保留当前 CLI 实际存在的命令
   - 移除当前 CLI 中尚未暴露的 `refresh-stock-master`、`scan-daily-bar-gaps`、`repair-daily-bars` 示例
   - 更新 Markdown 运维流程，使其与当前代码一致

4. 更新 / 新增测试
   - 更新 `tests/test_daily_bar_ops_checklist.py`
   - 新增 `tests/test_daily_bar_cli_25_26_smoke.py`
   - 覆盖 final checkpoint 与 batch dry-run 子命令不再走 `unknown command`

## 本地验证

```powershell
python -m pytest tests/test_daily_bar_cli_25_26_smoke.py tests/test_daily_bar_ops_checklist.py -q
python -m compileall src tests
```

当前沙盒验证结果：

```text
10 passed
compileall src tests: passed
```
