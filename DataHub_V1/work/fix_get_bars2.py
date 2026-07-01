with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 当前写法是 _should_use AND router not None，需要改成只判断 _should_use
old = '''        if self._should_use_bar_provider_router(normalized_source) and self._bar_provider_router is not None:

            return self._get_bars_via_provider_router('''

new = '''        if self._should_use_bar_provider_router(normalized_source):
            if self._bar_provider_router is None:
                raise BarProviderRouterNotConfiguredError()

            return self._get_bars_via_provider_router('''

if old in content:
    content = content.replace(old, new)
    print('OK')
else:
    print('NOT FOUND')
    idx = content.find('_should_use_bar_provider_router(normalized_source)')
    if idx >= 0:
        print(repr(content[idx:idx+400]))

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)
