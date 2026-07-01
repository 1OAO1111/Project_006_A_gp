with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# ===== Step 2: 修 get_bars — 加新方法 + 替换 get_bars =====
# 在 get_bars 方法之前插入辅助方法

old_get_bars_sig = '''    def get_bars(
        self,
        symbol: str,'''

new_helpers_and_get_bars = '''    _EXPLICIT_BAR_PROVIDER_SOURCES = frozenset({'baostock', 'akshare'})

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
        return False

    def get_bars(
        self,
        symbol: str,'''

content = content.replace(old_get_bars_sig, new_helpers_and_get_bars, 1)

# ===== Step 3: 替换 get_bars 体 =====
old_get_bars_body = '''        freq: str,
        start,
        end,
        adjust: str = "none",
        source: str = "auto",
        force_refresh: bool = False,
        update_latest: bool = False,
        **kwargs,
    ) -> pd.DataFrame:
        """
        Public bars API.

        第 17 步：
        1. source="baostock" 下 router enabled -> ProviderRouter
        2. source="auto" 下 router enabled -> ProviderRouter
        3. source="auto" 下 router disabled -> legacy
        4. 其他 source -> legacy
        """
        if self._should_use_bar_provider_router_for_bars(source):
            provider_kwargs = {"adjust": adjust}
            return self._get_bars_via_provider_router(
                symbol=symbol,
                frequency=freq,
                start=start,
                end=end,
                source=source,
                provider_kwargs=provider_kwargs,
            )

        return self._get_bars_legacy(
            symbol=symbol,
            frequency=freq,
            start=start,
            end=end,
            source=source,
            force_refresh=force_refresh,
            update_latest=update_latest,
            adjust=adjust,
        )'''

new_get_bars_body = '''        freq: str = "1d",
        start=None,
        end=None,
        adjust: str = "none",
        source: str = "auto",
        force_refresh: bool = False,
        update_latest: bool = False,
        **kwargs,
    ) -> pd.DataFrame:
        """
        Public bars API.

        路由逻辑：
        1. source="baostock"/"akshare" -> ProviderRouter
        2. source="auto" + router enabled -> ProviderRouter
        3. 其他 -> legacy
        """
        normalized_source = self._normalize_bar_source(source)

        if self._should_use_bar_provider_router(normalized_source):
            return self._get_bars_via_provider_router(
                symbol=symbol,
                frequency=freq,
                start=start,
                end=end,
                source=normalized_source,
                adjust=adjust,
                force_refresh=force_refresh,
                update_latest=update_latest,
                **kwargs,
            )

        return self._get_bars_legacy(
            symbol=symbol,
            frequency=freq,
            start=start,
            end=end,
            source=source,
            force_refresh=force_refresh,
            update_latest=update_latest,
            adjust=adjust,
        )'''

content = content.replace(old_get_bars_body, new_get_bars_body)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Steps 2-3 done: get_bars + helpers')
