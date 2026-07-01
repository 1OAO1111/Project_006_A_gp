import re

with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

old_init = '''        self._bar_provider_router = bar_provider_router
        self._bar_provider_order = bar_provider_order
        self._bar_provider_router_enabled = False

        if enable_bar_provider_router:
            if self._bar_provider_router is None:
                self._bar_provider_router = build_default_bar_provider_router(
                    existing_fetcher=self._get_bars_legacy,
                    provider_order=bar_provider_order,
                    baostock_client=self.baostock_client,
                    include_akshare=True,
                )'''

new_init = '''        self._bar_provider_router = bar_provider_router
        self._bar_provider_order = bar_provider_order
        self._bar_provider_router_enabled = False
        self.enable_bar_provider_router = bool(enable_bar_provider_router)

        if self.enable_bar_provider_router and self._bar_provider_router is None:
            raise BarProviderRouterNotConfiguredError(
                'bar_provider_router is not configured but enable_bar_provider_router=True'
            )'''

content = content.replace(old_init, new_init)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Step 1 done: __init__')
