with open('src/providers/bar_provider_router_factory.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. 函数签名：include_akshare: bool = False -> Optional[bool] = None
content = content.replace(
    'include_akshare: bool = False,',
    'include_akshare: Optional[bool] = None,'
)

# 2. config 解析：_prefer 里不要加默认 False
content = content.replace(
    'include_akshare = bool(_prefer(include_akshare, _cfg(config, \"include_akshare\"), False))',
    'include_akshare = _prefer(include_akshare, _cfg(config, \"include_akshare\"))'
)

# 3. 在 existing_name/baostock_name/akshare_name 之后加一行 bool() 转换
old_names = '''    existing_name = _norm_name(existing_provider_name or _DEFAULT_EXISTING_NAME)
    baostock_name = _norm_name(baostock_provider_name or _DEFAULT_BAOSTOCK_NAME)
    akshare_name = _norm_name(akshare_provider_name or _DEFAULT_AKSHARE_NAME)'''

new_names = '''    existing_name = _norm_name(existing_provider_name or _DEFAULT_EXISTING_NAME)
    baostock_name = _norm_name(baostock_provider_name or _DEFAULT_BAOSTOCK_NAME)
    akshare_name = _norm_name(akshare_provider_name or _DEFAULT_AKSHARE_NAME)

    include_akshare = bool(include_akshare)'''

content = content.replace(old_names, new_names)

with open('src/providers/bar_provider_router_factory.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Fixed include_akshare default swallow bug')
