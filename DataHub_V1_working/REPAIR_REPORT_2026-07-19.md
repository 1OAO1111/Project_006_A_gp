# DataHub V1 修复报告

## 修复内容

1. 重建缺失的 Daily Bars 模块：
   - `src/daily_bar_store.py`
   - `src/daily_bar_service.py`
   - `src/baostock_daily_bar_provider.py`
   - `src/daily_bar_adjustment.py`
   - `src/daily_bar_batch_update.py`
   - `src/daily_bar_repair_audit_reader.py`
2. 重写并整理 `src/daily_bar_cli.py`，恢复全部 README 所列子命令。
3. 为 `DataHub` 补充日线更新、读取、质量检查、批量更新和复权便利 API。
4. 修复 Daily Bars checkpoint Markdown 代码块格式。
5. 将依赖真实网络的 smoke 测试归入 `integration`，保证离线回归不访问 AkShare/BaoStock。
6. 新增缺失模块的离线单元测试和 fake BaoStock 端到端测试。
7. 新增 `.gitignore`、`pyproject.toml` 和 `datahub-daily-bars` console script。
8. 清理损坏的生成脚本、修复脚本、缓存和编译产物。

## 验收结果

- `python -m compileall -q src tests scripts`：通过
- 离线测试：`441 passed, 30 deselected`
- `python -m src.daily_bar_cli --help`：通过
- `daily-bars-final-checkpoint`：`required_passed=5, required_failed=0`
- `batch-update-daily-bars --dry-run`：通过

## 未执行范围

真实 AkShare、BaoStock、TDX 等在线接口测试需要本地安装全部依赖并具备可用网络，因此未作为本次离线修复的验收条件。运行在线测试前请执行：

```bash
python -m pip install -r requirements.txt
python scripts/validate_datahub_checkpoint.py --mode online
```
