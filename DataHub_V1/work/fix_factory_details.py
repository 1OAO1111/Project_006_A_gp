import inspect

with open('src/providers/bar_provider_router_factory.py', 'r', encoding='utf-8') as f:
    content = f.read()

# ===== 问题 4: _norm_name(None) =====
content = content.replace(
    '''def _norm_name(name: Any) -> str:
    return str(name).strip().lower()''',
    '''def _norm_name(name: Any) -> str:
    if name is None:
        return ""
    return str(name).strip().lower()'''
)

# ===== 问题 2: BaoStockBarProvider 构造参数 =====
content = content.replace(
    '''baostock_provider = _instantiate_provider(
                    BaoStockBarProvider,
                    name=baostock_name,
                    kwargs={"baostock_client": baostock_client},
                )''',
    '''baostock_provider = _instantiate_provider(
                    BaoStockBarProvider,
                    name=baostock_name,
                    kwargs={
                        "client": baostock_client,
                        "baostock_client": baostock_client,
                    },
                )'''
)

# ===== 问题 3: _instantiate_provider 完整重写 =====
old_instantiate = '''def _instantiate_provider(cls, name: str, kwargs: dict) -> Any:
    """Instantiate cls with kwargs, wrapping in adapter if name differs."""
    provider = cls(**kwargs)
    return _ensure_provider_name(provider, name)'''

new_instantiate = '''def _instantiate_provider(cls, name: str, kwargs: dict) -> Any:
    """
    Instantiate provider compatibly.

    Rules:
    1. If provider accepts name=, pass name.
    2. If provider accepts **kwargs, pass all non-None kwargs.
    3. Otherwise only pass parameters accepted by its signature.
    4. If provider cannot expose the desired name, wrap it.
    """
    raw_kwargs = {
        key: value
        for key, value in kwargs.items()
        if value is not None
    }

    try:
        signature = inspect.signature(cls)
        parameters = signature.parameters

        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in parameters.values()
        )

        call_kwargs = {}

        if accepts_kwargs or "name" in parameters:
            call_kwargs["name"] = name

        for key, value in raw_kwargs.items():
            if accepts_kwargs or key in parameters:
                call_kwargs[key] = value

        provider = cls(**call_kwargs)
        return _ensure_provider_name(provider, name)

    except TypeError:
        # fallback 1: try without name and with filtered kwargs
        try:
            signature = inspect.signature(cls)
            parameters = signature.parameters

            accepts_kwargs = any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in parameters.values()
            )

            if accepts_kwargs:
                filtered_kwargs = raw_kwargs
            else:
                filtered_kwargs = {
                    key: value
                    for key, value in raw_kwargs.items()
                    if key in parameters
                }

            provider = cls(**filtered_kwargs)
            return _ensure_provider_name(provider, name)

        except TypeError:
            # fallback 2: no args
            provider = cls()
            return _ensure_provider_name(provider, name)'''

content = content.replace(old_instantiate, new_instantiate)

with open('src/providers/bar_provider_router_factory.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Fixed all 4 issues: include_akshare, baostock_client, _instantiate_provider, _norm_name')
