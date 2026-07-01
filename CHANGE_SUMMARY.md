# 通达信板块功能修复记录

## 问题一：没有可用的通达信服务器

初始真实调用报错：

```text
TdxSectorConnectionError: 没有可用的通达信服务器
```

原实现只尝试导入旧路径：

```python
from pytdx.config.hosts import hq_hosts
```

当前环境没有该模块，异常被捕获后候选服务器列表为空。

### 修复

服务器来源按以下顺序解析：

1. `.env` 中的 `TDX_SECTOR_HOST`
2. 构造函数传入的 `hosts`
3. `mootdx.consts.HQ_HOSTS`
4. `tdxpy.constants.hq_hosts`
5. `pytdx.config.hosts.hq_hosts`
6. 内置通达信标准行情服务器列表

显式配置的服务器始终具有最高优先级。

## 问题二：缺少真实行情依赖

真实运行随后报错：

```text
tdxpy: No module named 'tdxpy'
pytdx: No module named 'pytdx'
```

### 修复

安装：

```powershell
python -m pip install -U tdxpy mootdx
```

Provider 的行情 API 创建逻辑同时兼容：

```python
tdxpy.hq.TdxHq_API
pytdx.hq.TdxHq_API
```

## 问题三：板块名称变成股票代码

真实调用曾返回：

```text
sector_name = 0024890
member_count = 1724
```

但直接查看文件开头时又能得到正常数据：

```text
blockname = 通达信88
code = 000408
```

进一步检查发现，旧版板块解析器按固定宽度处理记录。现代 `block_gn.dat` 中存在超过旧容量的板块记录，导致解析游标跨入下一条记录，后续股票代码被错误识别为板块名称。

### 修复

不再调用旧版固定布局解析：

```python
api.get_and_parse_block_info(filename)
```

改为：

1. 调用 `get_block_info_meta()` 获取文件大小
2. 使用 `get_block_info()` 分块下载完整原始文件
3. 从文件头读取板块数量
4. 根据文件总长度和板块数量动态推导记录宽度
5. 根据实际代码槽容量解析每个板块
6. 对板块名称和股票代码进行语义校验

## 数据质量校验

新增校验会拒绝以下异常结果并自动尝试下一服务器：

- 空 DataFrame
- 缺少 `blockname` 或 `code`
- 六位股票代码比例过低
- 纯数字板块名称比例异常
- 含文字的板块名称比例过低
- 板块数量异常
- 成分数量超过当前记录容量
- 文件长度或记录宽度无法正确推导

## 回归测试新增项

新增覆盖：

- 内置服务器列表可用
- 显式服务器优先级
- 注入服务器不与内置列表混合
- 纯数字损坏板块名称被拒绝
- 正常中文板块名称被接受
- 动态记录宽度支持超过 400 个成员

最终 Provider 测试：

```text
12 passed
```

相关完整回归：

```text
126 passed in 5.51s
```
