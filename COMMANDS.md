# 通达信板块常用命令

## 安装依赖

```powershell
python -m pip install -U tdxpy mootdx
```

## 验证依赖

```powershell
python -c "import tdxpy; print('tdxpy ok')"
python -c "from tdxpy.hq import TdxHq_API; print('TdxHq_API ok')"
```

## 语法检查

```powershell
python -m py_compile src\providers\tdx\sector.py
```

## Provider 测试

```powershell
python -m pytest tests\test_tdx_sector_provider.py -v
```

## 完整相关回归

```powershell
python -m pytest tests\test_frequency.py tests\test_coverage.py tests\test_datahub_incremental.py tests\test_datahub_latest_update.py tests\test_tdx_sector_provider.py tests\test_sector.py tests\test_datahub_sector.py -v
```

## 真实读取概念板块

```powershell
python -c "from src.providers.tdx.sector import TdxSectorProvider; p=TdxSectorProvider(timeout=5,max_hosts=12); df=p.fetch_members('concept'); print(df[['sector_name']].drop_duplicates().head(30).to_string(index=False)); print('rows=',len(df),'sectors=',df['sector_name'].nunique())"
```

## 强制刷新缓存

```powershell
python -c "from src.datahub import DataHub; h=DataHub(); print(h.refresh_sectors('concept').head(30).to_string(index=False)); h.close()"
```

## 查询板块列表

```powershell
python -c "from src.datahub import DataHub; h=DataHub(); print(h.get_sector_list('concept').head(30).to_string(index=False)); h.close()"
```

## 查询板块成员

```powershell
python -c "from src.datahub import DataHub; h=DataHub(); print(h.get_sector_members('DeepSeek', sector_type='concept').head(30).to_string(index=False)); h.close()"
```

## 查询股票所属板块

```powershell
python -c "from src.datahub import DataHub; h=DataHub(); print(h.get_stock_sectors('000063.SZ', sector_type='concept').head(30).to_string(index=False)); h.close()"
```

## 缓存命中检查

```powershell
python -c "from src.datahub import DataHub; h=DataHub(); print(len(h.get_sector_list('concept'))); print(len(h.get_sector_list('concept'))); print(h._ensure_sector_manager().get_fetch_log(10).to_string(index=False)); h.close()"
```

## 数据一致性检查

```powershell
python -c "import pandas as pd; from src.datahub import DataHub; h=DataHub(); sectors=h.get_sector_list('concept'); frames=[h.get_sector_members(x.sector_code, sector_type='concept') for x in sectors.itertuples(index=False)]; df=pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(); print('sectors=',len(sectors)); print('rows=',len(df)); print('listed_rows=',int(sectors['member_count'].sum())); print('duplicate_pairs=',df.duplicated(['sector_code','member_symbol']).sum()); print('numeric_names=',df['sector_name'].astype(str).str.fullmatch(r'\d+').sum()); print('empty_names=',df['sector_name'].astype(str).str.strip().eq('').sum()); h.close()"
```
