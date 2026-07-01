with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# ===== Step 5: 修 _get_bars_via_provider_router =====
old_via = '''    def _get_bars_via_provider_router(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        source: object,
        provider_kwargs: dict[str, object] | None = None,
    ) -> pd.DataFrame:
        \"\"\"
        Fetch bars through sidecar ProviderRouter.

        支持以下 source：
        source=\"baostock\"
        source=\"akshare\"
        \"\"\"
        import inspect

        normalized_source = self._ensure_bar_provider_router_can_handle_source(source)

        router = self._bar_provider_router
        if router is None:
            raise BarProviderRouterNotConfiguredError(
                \"Cannot use ProviderRouter because no router is configured.\"
            )

        request = self._build_bar_provider_request(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            source=normalized_source,
            provider_kwargs=provider_kwargs,
        )

        router_get_bars = router.get_bars

        try:
            sig = inspect.signature(router_get_bars)
            params = sig.parameters

            accepts_request = \"request\" in params
            accepts_var_kwargs = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in params.values()
            )

            if accepts_request or accepts_var_kwargs:
                return router_get_bars(
                    request=request,
                    source=normalized_source,
                )

            return router_get_bars(
                symbol=symbol,
                frequency=frequency,
                start=start,
                end=end,
                source=normalized_source,
            )

        except (TypeError, ValueError):
            try:
                return router_get_bars(request=request, source=normalized_source)
            except TypeError:
                return router_get_bars(
                    symbol=symbol,
                    frequency=frequency,
                    start=start,
                    end=end,
                    source=normalized_source,
                )'''

new_via = '''    def _get_bars_via_provider_router(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        source: object,
        adjust: object = None,
        force_refresh: bool = False,
        update_latest: bool = False,
        provider_kwargs: dict[str, object] | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        \"\"\"
        Fetch bars through sidecar ProviderRouter.
        优先新 API：request=..., source=...
        兼容旧 fake router：只接受 request=
        \"\"\"
        import inspect

        normalized_source = self._ensure_bar_provider_router_can_handle_source(source)

        router = self._bar_provider_router
        if router is None:
            raise BarProviderRouterNotConfiguredError(
                \"Cannot use ProviderRouter because no router is configured.\"
            )

        request = self._build_bar_provider_request(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            source=normalized_source,
            adjust=adjust,
            provider_kwargs=provider_kwargs,
        )

        router_get_bars = router.get_bars

        # 优先新 API：request + source
        try:
            return router_get_bars(request=request, source=normalized_source)
        except TypeError as exc:
            message = str(exc)

            # Fake router 只接受 request，不接受 source
            if \"source\" in message and \"unexpected keyword argument\" in message:
                return router_get_bars(request=request)

            # 旧 router 不接受 request
            if \"request\" in message and \"unexpected keyword argument\" in message:
                return router_get_bars(
                    symbol=symbol,
                    frequency=frequency,
                    start=start,
                    end=end,
                    source=normalized_source,
                    **kwargs,
                )

            raise'''

content = content.replace(old_via, new_via)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Step 5 done: _get_bars_via_provider_router')
