# src/providers/bar_provider_router_factory.py
from __future__ import annotations

import inspect
from typing import Any, Optional, Sequence

from src.providers.akshare_bar_provider import AkShareBarProvider
from src.providers.free_stockdb_bar_provider import FreeStockDBBarProvider
from src.providers.free_stockdb_bar_provider import FreeStockDBBarProvider
from src.providers.baostock_bar_provider import BaoStockBarProvider
from src.providers.bar_provider_health import BarProviderHealthRegistry
from src.providers.existing_bar_provider import ExistingBarProvider
from src.providers.health_aware_bar_provider_router import HealthAwareBarProviderRouter


# Backward-compatible constants
DEFAULT_EXISTING_PROVIDER_NAME = "existing"
DEFAULT_BAOSTOCK_PROVIDER_NAME = "baostock"
DEFAULT_AKSHARE_PROVIDER_NAME = "akshare"
DEFAULT_FREE_STOCKDB_PROVIDER_NAME = "free_stockdb"
DEFAULT_BAR_PROVIDER_ORDER = (DEFAULT_EXISTING_PROVIDER_NAME, DEFAULT_BAOSTOCK_PROVIDER_NAME)


from dataclasses import dataclass


@dataclass(frozen=True)
class BarProviderRouterFactoryConfig:
    """Deprecated: kept for backward compatibility."""
    enable_existing: bool = True
    enable_baostock: bool = True
    existing_provider_name: str = DEFAULT_EXISTING_PROVIDER_NAME
    baostock_provider_name: str = DEFAULT_BAOSTOCK_PROVIDER_NAME
    provider_order: Optional[Sequence[str]] = None
    health_failure_threshold: int = 3
    health_cooldown_seconds: int = 300
    baostock_auto_login: bool = False
    include_akshare: bool = False
    akshare_provider_name: str = DEFAULT_AKSHARE_PROVIDER_NAME

class BarProviderRouterFactoryError(ValueError):
    pass


class MissingExistingFetcherError(BarProviderRouterFactoryError):
    pass


class NoEnabledBarProviderError(BarProviderRouterFactoryError):
    pass


class InvalidBarProviderOrderError(BarProviderRouterFactoryError):
    pass


_DEFAULT_EXISTING_NAME = "existing"
_DEFAULT_BAOSTOCK_NAME = "baostock"
_DEFAULT_AKSHARE_NAME = "akshare"


class _NamedProviderAdapter:
    """Wrap a provider so we can override its .name without touching the original."""

    def __init__(self, provider: Any, name: str) -> None:
        self.provider = provider
        self.name = name

    def get_bars(self, *args: Any, **kwargs: Any) -> Any:
        return self.provider.get_bars(*args, **kwargs)

    def supports_frequency(self, *args: Any, **kwargs: Any) -> bool:
        sf = getattr(self.provider, "supports_frequency", None)
        if callable(sf):
            return sf(*args, **kwargs)
        return True

    def __getattr__(self, item: str) -> Any:
        return getattr(self.provider, item)


def _norm_name(name: Any) -> str:
    if name is None:
        return ""
    return str(name).strip().lower()


def _cfg(config: Any, name: str) -> Any:
    if config is None:
        return None
    if isinstance(config, dict):
        return config.get(name)
    return getattr(config, name, None)


def _has_cfg(config: Any, name: str) -> bool:
    if config is None:
        return False
    if isinstance(config, dict):
        return name in config
    return hasattr(config, name)


def _prefer(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def _contains_name(values: Optional[Sequence[Any]], name: str) -> bool:
    if values is None:
        return False
    normalized = _norm_name(name)
    return any(_norm_name(v) == normalized for v in values)


def _get_provider_name(provider: Any) -> str:
    name = getattr(provider, "name", None)
    if name is None:
        raise ValueError("bar provider must have a name attribute")
    return _norm_name(name)


def _find_duplicates(values: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    duplicates: list[str] = []
    for value in values:
        if value in seen and value not in duplicates:
            duplicates.append(value)
        seen.add(value)
    return duplicates


def _ensure_provider_name(provider: Any, expected_name: str) -> Any:
    """If provider doesn't have the expected name, wrap it."""
    actual = _norm_name(getattr(provider, "name", None) or "")
    if actual == expected_name:
        return provider
    return _NamedProviderAdapter(provider, expected_name)


def _instantiate_provider(cls, name: str, kwargs: dict) -> Any:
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
            return _ensure_provider_name(provider, name)


def _select_health(
    health: Any,
    health_registry: Any,
    health_config: Any,
) -> BarProviderHealthRegistry:
    if health_registry is not None:
        return health_registry
    if health is not None:
        return health
    if health_config is not None:
        if isinstance(health_config, dict):
            try:
                return BarProviderHealthRegistry(**health_config)
            except TypeError:
                pass
        try:
            return BarProviderHealthRegistry(config=health_config)
        except TypeError:
            try:
                return BarProviderHealthRegistry(health_config)
            except TypeError:
                pass
    return BarProviderHealthRegistry()


def _enabled_names_from_config(
    *,
    config: Any,
    existing_name: str,
    baostock_name: str,
) -> list[str]:
    if config is None:
        return [existing_name, baostock_name]

    has_enable_existing = _has_cfg(config, "enable_existing")
    has_enable_baostock = _has_cfg(config, "enable_baostock")

    if not has_enable_existing and not has_enable_baostock:
        return [existing_name, baostock_name]

    names: list[str] = []
    if bool(_cfg(config, "enable_existing")):
        names.append(existing_name)
    if bool(_cfg(config, "enable_baostock")):
        names.append(baostock_name)
    return names


def build_default_bar_provider_router(
    config: Any = None,
    *,
    existing_fetcher: Any = None,
    enabled_providers: Optional[Sequence[str]] = None,
    provider_order: Optional[Sequence[str]] = None,
    providers: Optional[Sequence[Any]] = None,
    existing_provider: Any = None,
    baostock_provider: Any = None,
    akshare_provider: Any = None,
    existing_provider_name: Optional[str] = None,
    baostock_provider_name: Optional[str] = None,
    akshare_provider_name: Optional[str] = None,
    baostock_client: Any = None,
    akshare_client: Any = None,
    include_akshare: Optional[bool] = None,
    include_free_stockdb: Optional[bool] = None,
    free_stockdb_provider: Any = None,
    free_stockdb_base_url: Optional[str] = None,
    health: Any = None,
    health_registry: Any = None,
    health_config: Any = None,
    **kwargs: Any,
) -> HealthAwareBarProviderRouter:
    # --- 解析 config ---
    if config is not None:
        existing_fetcher = _prefer(existing_fetcher, _cfg(config, "existing_fetcher"), _cfg(config, "fetcher"))
        enabled_providers = _prefer(enabled_providers, _cfg(config, "enabled_providers"))
        provider_order = _prefer(provider_order, _cfg(config, "provider_order"))
        providers = _prefer(providers, _cfg(config, "providers"))
        existing_provider = _prefer(existing_provider, _cfg(config, "existing_provider"))
        baostock_provider = _prefer(baostock_provider, _cfg(config, "baostock_provider"))
        akshare_provider = _prefer(akshare_provider, _cfg(config, "akshare_provider"))
        existing_provider_name = _prefer(existing_provider_name, _cfg(config, "existing_provider_name"))
        baostock_provider_name = _prefer(baostock_provider_name, _cfg(config, "baostock_provider_name"))
        akshare_provider_name = _prefer(akshare_provider_name, _cfg(config, "akshare_provider_name"))
        baostock_client = _prefer(baostock_client, _cfg(config, "baostock_client"))
        akshare_client = _prefer(akshare_client, _cfg(config, "akshare_client"))
        include_akshare = _prefer(include_akshare, _cfg(config, "include_akshare"))
        include_free_stockdb = _prefer(include_free_stockdb, _cfg(config, "include_free_stockdb"))
        free_stockdb_provider = _prefer(free_stockdb_provider, _cfg(config, "free_stockdb_provider"))
        free_stockdb_base_url = _prefer(free_stockdb_base_url, _cfg(config, "free_stockdb_base_url"))
        health = _prefer(health, _cfg(config, "health"))
        health_registry = _prefer(health_registry, _cfg(config, "health_registry"))
        health_config = _prefer(health_config, _cfg(config, "health_config"))

        # 兼容旧 config：health_failure_threshold / health_cooldown_seconds
        if health_config is None:
            hf = _cfg(config, "health_failure_threshold")
            hc = _cfg(config, "health_cooldown_seconds")
            if hf is not None or hc is not None:
                health_config = {"failure_threshold": hf, "cooldown_seconds": hc}

    existing_name = _norm_name(existing_provider_name or _DEFAULT_EXISTING_NAME)
    baostock_name = _norm_name(baostock_provider_name or _DEFAULT_BAOSTOCK_NAME)
    akshare_name = _norm_name(akshare_provider_name or _DEFAULT_AKSHARE_NAME)
    free_stockdb_name = _norm_name(DEFAULT_FREE_STOCKDB_PROVIDER_NAME)

    include_akshare = bool(include_akshare)

    if enabled_providers is None:
        enabled_names = _enabled_names_from_config(
            config=config,
            existing_name=existing_name,
            baostock_name=baostock_name,
        )
    else:
        enabled_names = [_norm_name(n) for n in enabled_providers]

    if providers is None and not enabled_names:
        raise NoEnabledBarProviderError("no enabled bar provider")

    built_providers: list[Any] = []

    if providers is not None:
        built_providers = list(providers)
    else:
        if existing_name in enabled_names:
            if existing_provider is None:
                if existing_fetcher is None:
                    raise MissingExistingFetcherError(
                        "existing_fetcher is required when existing provider is enabled"
                    )
                existing_provider = _instantiate_provider(
                    ExistingBarProvider,
                    name=existing_name,
                    kwargs={"fetcher": existing_fetcher},
                )
            existing_provider = _ensure_provider_name(existing_provider, existing_name)
            built_providers.append(existing_provider)

        if baostock_name in enabled_names:
            if baostock_provider is None:
                baostock_provider = _instantiate_provider(
                    BaoStockBarProvider,
                    name=baostock_name,
                    kwargs={
                        "client": baostock_client,
                        "baostock_client": baostock_client,
                    },
                )
            baostock_provider = _ensure_provider_name(baostock_provider, baostock_name)
            built_providers.append(baostock_provider)

    should_register_akshare = (
        include_akshare
        or akshare_provider is not None
        or _contains_name(provider_order, akshare_name)
    )

    if should_register_akshare:
        if akshare_provider is None:
            akshare_provider = _instantiate_provider(
                AkShareBarProvider,
                name=akshare_name,
                kwargs={"client": akshare_client},
            )
        akshare_provider = _ensure_provider_name(akshare_provider, akshare_name)
        built_providers.append(akshare_provider)
    should_register_fsdb = (
        include_free_stockdb
        or free_stockdb_provider is not None
        or _contains_name(provider_order, free_stockdb_name)
    )

    if should_register_fsdb:
        if free_stockdb_provider is None:
            fsdb_kwargs = {}
            if free_stockdb_base_url is not None:
                fsdb_kwargs["base_url"] = free_stockdb_base_url
            free_stockdb_provider = _instantiate_provider(
                FreeStockDBBarProvider,
                name=free_stockdb_name,
                kwargs=fsdb_kwargs,
            )
        free_stockdb_provider = _ensure_provider_name(free_stockdb_provider, free_stockdb_name)
        built_providers.append(free_stockdb_provider)


    provider_names = [_get_provider_name(p) for p in built_providers]

    if provider_order is None:
        final_provider_order = [
            name for name in enabled_names
            if name in provider_names
        ]
    else:
        final_provider_order = [_norm_name(n) for n in provider_order]

        duplicates = _find_duplicates(final_provider_order)
        if duplicates:
            raise InvalidBarProviderOrderError(
                f"duplicate bar provider(s) in provider_order: {duplicates}"
            )

        unknown = [
            name for name in final_provider_order
            if name not in provider_names
        ]
        if unknown:
            raise InvalidBarProviderOrderError(
                f"unknown bar provider(s) in provider_order: {unknown}"
            )

        for name in enabled_names:
            if name in provider_names and name not in final_provider_order:
                final_provider_order.append(name)

    health_obj = _select_health(
        health=health,
        health_registry=health_registry,
        health_config=health_config,
    )

    return HealthAwareBarProviderRouter(
        providers=built_providers,
        provider_order=final_provider_order,
        health=health_obj,
    )




