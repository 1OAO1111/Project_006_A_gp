with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# ===== Step 4: 修 _build_bar_provider_request =====
old_build = '''    def _build_bar_provider_request(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        source: str,
        provider_kwargs: dict[str, object] | None = None,
    ) -> BarRequest:
        \"\"\"Build BarRequest for ProviderRouter. Excludes source (handled by router).\"\"\"
        kwargs = {
            \"symbol\": symbol,
            \"frequency\": frequency,
            \"start\": start,
            \"end\": end,
        }
        if provider_kwargs:
            kwargs.update(provider_kwargs)
        return BarRequest(**{k: v for k, v in kwargs.items() if v is not None})'''

new_build = '''    def _build_bar_provider_request(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        source: str,
        adjust: object = None,
        provider_kwargs: dict[str, object] | None = None,
    ):
        \"\"\"Build BarRequest for ProviderRouter. Inspect signature to filter unsupported args.\"\"\"
        values = {
            \"symbol\": symbol,
            \"frequency\": frequency,
            \"start\": start,
            \"end\": end,
        }
        if adjust is not None:
            values[\"adjust\"] = adjust
        if provider_kwargs:
            values.update(provider_kwargs)

        try:
            signature = inspect.signature(BarRequest)
            parameters = signature.parameters
            accepts_kwargs = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in parameters.values()
            )
            if accepts_kwargs:
                filtered = {k: v for k, v in values.items() if v is not None}
            else:
                filtered = {
                    k: v for k, v in values.items()
                    if k in parameters and v is not None
                }
            return BarRequest(**filtered)
        except TypeError:
            pass
        return BarRequest(symbol=symbol, frequency=frequency, start=start, end=end)'''

content = content.replace(old_build, new_build)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Step 4 done: _build_bar_provider_request')
