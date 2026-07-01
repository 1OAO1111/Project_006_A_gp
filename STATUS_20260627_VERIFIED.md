# DataHub_V1 验证版状态

日期：2026-06-27

当前版本标记：

DataHub_V1_incremental_and_tdx_sector_verified

## 已完成

1. 多频率增量拉取通过：5m、1d、1w、1mo
2. 通达信概念板块模块通过
3. py_compile 通过
4. pytest 126 passed
5. requirements.txt 已固定：
   - tdxpy==0.2.7
   - mootdx==0.11.7
6. 项目完整备份已完成
7. 回归测试脚本已完成

## 2026-06-27 下一阶段验证

新增：

- tests/test_tdx_sector_online_integration.py

在线集成测试结果：

- test_concept_online_returns_valid_dataframe：通过
- test_style_online_returns_valid_dataframe：通过
- test_index_online_returns_valid_dataframe：通过
- test_default_online_returns_valid_dataframe：通过
- test_industry_raises_unsupported：通过

结论：

- concept / style / index / default 均可真实联网读取
- 每类在线结果均满足：
  - DataFrame 非空
  - 必要字段存在
  - 板块名称非空
  - 股票代码格式正确
  - duplicate_pairs = 0
- industry 不冒充 default，会明确抛出 UnsupportedTdxSectorType
- 普通回归 126 项仍然通过

## 2026-06-27 行业板块 AKShare 接入

新增文件：

- src/providers/akshare/__init__.py
- src/providers/akshare/industry_sector.py
- tests/test_akshare_industry_sector_provider.py（20 项单元测试）
- tests/test_datahub_industry_sector.py（6 项集成测试）
- tests/test_industry_sector_online_integration.py（1 smoke + 2 slow）

Provider 特性：

- 从 AKShare 东方财富接口获取行业板块列表及成分股
- 优先使用 AKShare 原始板块代码（BKxxxx），兜底 SHA1 hash
- 股票代码自动标准化为 000001.SZ / 600519.SH / 430047.BJ
- 构造函数支持 max_sectors 控制测试范围
- 构造函数支持 _akshare_module 注入 mock
- 构造函数支持 min_industry_count / min_member_rows 控制质量阈值
- 失败时不写入缓存，旧缓存不受影响
- 写入 fetch_log status=failed 记录

Provider 层语义校验（默认）：

- industry_count >= 20
- member_rows >= 1000
- empty_names == 0
- invalid_stock_codes == 0
- duplicate_pairs == 0

测试结果：

- 单元测试 20/20 通过
- DataHub 集成测试 6/6 通过
- 普通回归 126 项仍然通过
- 全量 152 项通过

## 测试分层

日常默认跑（约 15 秒）：

.\run_regression.ps1
pytest tests/test_akshare_industry_sector_provider.py
pytest tests/test_datahub_industry_sector.py
pytest tests/test_industry_sector_online_integration.py -m "integration and not slow_integration"

手动验收才跑（约 10 分钟）：

pytest tests/test_industry_sector_online_integration.py -m "slow_integration"

## 当前结论

当前版本可以作为稳定基线版本。

后续开发前，应先运行：

.\run_regression.ps1

确认仍然是 126 passed 后，再继续修改。

## 暂不建议修改的核心文件

- src/datahub.py
- src/frequency.py
- src/coverage.py
- src/sector.py
- src/sector_store.py
- src/providers/tdx/sector.py

除非有新增失败用例，否则不要重构这些核心逻辑。