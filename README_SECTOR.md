# DataHub_V1 通达信板块功能说明

## 状态

通达信概念板块功能已完成端到端修复并通过验收。

当前验证结果：

- Python 语法检查通过
- 板块 Provider 测试：12 项通过
- 项目相关完整回归：126 项通过
- 通达信真实服务器连接成功
- 概念板块文件下载与动态解析成功
- DuckDB 快照刷新成功
- 板块列表、板块成员、个股所属板块查询正常
- 缓存重复查询不产生新的抓取记录

## 当前数据规模

本次真实刷新结果：

```text
概念板块数：270
板块—成分股关系数：40,835
重复 sector_code/member_symbol：0
纯数字板块名称：0
空板块名称：0
```

示例板块名称：

```text
3D打印
5G概念
6G概念
AIGC概念
AI医疗
AI智能体
ChatGPT
DeepSeek
```

## 运行依赖

建议在项目依赖中固定：

```text
tdxpy==0.2.7
mootdx==0.11.7
```

安装命令：

```powershell
python -m pip install -U tdxpy mootdx
```

`mootdx 0.11.7` 会安装 `tdxpy 0.2.7`。当前版本会提示：

```text
mootdx 0.11.7 does not provide the extra 'all'
```

因此项目文档中不建议再使用：

```powershell
python -m pip install -U "mootdx[all]"
```

## API 示例

### 查询概念板块列表

```python
from src.datahub import DataHub

hub = DataHub()
try:
    sectors = hub.get_sector_list("concept")
    print(sectors.head())
finally:
    hub.close()
```

### 强制刷新概念板块

```python
from src.datahub import DataHub

hub = DataHub()
try:
    sectors = hub.refresh_sectors("concept")
    print(sectors.head())
finally:
    hub.close()
```

### 查询板块成员

```python
from src.datahub import DataHub

hub = DataHub()
try:
    members = hub.get_sector_members(
        "DeepSeek",
        sector_type="concept",
    )
    print(members.head())
finally:
    hub.close()
```

### 查询股票所属板块

```python
from src.datahub import DataHub

hub = DataHub()
try:
    sectors = hub.get_stock_sectors(
        "000063.SZ",
        sector_type="concept",
    )
    print(sectors.head())
finally:
    hub.close()
```

## 缓存行为

板块快照写入 DuckDB。缓存未过期时，重复调用：

```python
hub.get_sector_list("concept")
```

会直接读取缓存，不再访问通达信服务器。

强制刷新使用：

```python
hub.refresh_sectors("concept")
```

或者：

```python
hub.get_sector_list("concept", refresh=True)
```

## 已知边界

部分大型概念板块的成分数量恰好为 400，例如某些 AI、通信、算力或新能源相关概念。这是当前通达信源文件返回的数据特征。DataHub 会完整保存源文件中的成员，但不能保证源端不存在容量限制。

行业板块当前未映射到 `block.dat`，以避免将默认板块错误标记为行业板块。
