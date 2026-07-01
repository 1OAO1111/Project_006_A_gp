with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 找到 get_bars 里 _should_use 之后的调用块
old_block = '''        if self._should_use_bar_provider_router(normalized_source):
            return self._get_bars_via_provider_router('''

new_block = '''        if self._should_use_bar_provider_router(normalized_source):
            if self._bar_provider_router is None:
                raise BarProviderRouterNotConfiguredError()

            return self._get_bars_via_provider_router('''

if old_block in content:
    content = content.replace(old_block, new_block)
    print('OK: added router None check')
else:
    print('NOT FOUND')
    # Show what's there
    idx = content.find('_should_use_bar_provider_router(normalized_source)')
    if idx >= 0:
        print(repr(content[idx:idx+300]))
    else:
        print('pattern not found')

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)
