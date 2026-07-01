with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 替换 _should_use_bar_provider_router 和相关辅助方法
old_methods = '''    _EXPLICIT_BAR_PROVIDER_SOURCES = frozenset({'baostock', 'akshare'})

    def _normalize_bar_source(self, source):
        if source is None:
            return 'auto'
        return str(source).strip().lower()

    def _should_use_bar_provider_router(self, source):
        if self._bar_provider_router is None:
            return False
        if source in self._EXPLICIT_BAR_PROVIDER_SOURCES:
            return True
        if source == 'auto' and self.enable_bar_provider_router:
            return True
        return False'''

new_methods = '''    _EXPLICIT_BAR_PROVIDER_SOURCES = frozenset({'baostock', 'akshare'})

    def _normalize_bar_source(self, source):
        if source is None:
            return 'auto'
        return str(source).strip().lower()

    def _is_explicit_bar_provider_router_source(self, source) -> bool:
        normalized = self._normalize_bar_source(source)
        return normalized in self._EXPLICIT_BAR_PROVIDER_SOURCES

    def _is_auto_bar_provider_router_source(self, source) -> bool:
        normalized = self._normalize_bar_source(source)
        return normalized == 'auto'

    def _should_use_bar_provider_router(self, source) -> bool:
        normalized = self._normalize_bar_source(source)

        # 关键：显式 source 永远要求走 ProviderRouter
        # 不要在这里判断 router 是否存在
        if self._is_explicit_bar_provider_router_source(normalized):
            return True

        # auto 只有在 feature flag 开启且 router 已配置时才走 ProviderRouter
        if self._is_auto_bar_provider_router_source(normalized):
            return (
                self._bar_provider_router is not None
                and bool(self._bar_provider_router_enabled)
            )

        return False'''

if old_methods in content:
    content = content.replace(old_methods, new_methods)
    print('OK: replaced')
else:
    print('NOT FOUND')
    # Check if _should_use_bar_provider_router exists at all
    if '_should_use_bar_provider_router' in content:
        idx = content.find('_should_use_bar_provider_router')
        print(f'Found at {idx}: {repr(content[idx:idx+500])}')
    else:
        print('_should_use_bar_provider_router not in file')

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)
