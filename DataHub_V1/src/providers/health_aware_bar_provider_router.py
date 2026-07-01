# src/providers/health_aware_bar_provider_router.py
from __future__ import annotations

import inspect
from typing import Any, Iterable, Optional, Sequence

import pandas as pd

from src.providers.bars_base import BarRequest
from src.providers.bar_provider_health import BarProviderHealthRegistry
from src.providers.bar_provider_router import (
    BarProviderRoute,
    NoBarProviderAvailableError,
)


class AllBarProvidersFailedError(RuntimeError):
    """Raised when all auto-selected bar providers failed."""


class HealthAwareBarProviderRouter:
    def __init__(
        self,
        providers: Optional[Sequence[Any]] = None,
        routes: Optional[Sequence[Any]] = None,
        provider_order: Optional[Sequence[str]] = None,
        health_registry: Optional[BarProviderHealthRegistry] = None,
        health: Optional[BarProviderHealthRegistry] = None,
        **kwargs: Any,
    ) -> None:
        # 兼容旧测试传 health= 而非 health_registry=
        if health_registry is None:
            health_registry = health

        if routes is not None:
            self._routes = self._normalize_routes(routes)
        else:
            self._routes = self._normalize_providers(providers or [])
        self._providers = self._routes
        if provider_order is None:
            provider_order = list(self._routes.keys())
        self._provider_order = list(provider_order)
        self.provider_order = self._provider_order
        self.routes = self._routes
        self.providers = self._routes
        self._health_registry = health_registry or BarProviderHealthRegistry()

        # 兼容旧测试：router.health.get_state(...)
        self.health = self._health_registry

    def get_bars(
        self,
        *args: Any,
        request: Optional[BarRequest] = None,
        source: str = "auto",
        **kwargs: Any,
    ) -> pd.DataFrame:
        if "source" in kwargs:
            source = kwargs.pop("source")
        source = self._normalize_source(source)
        request = self._coerce_bar_request(args=args, request=request, kwargs=kwargs)
        if source != "auto":
            return self._get_bars_from_explicit_provider(
                request=request, source=source
            )
        return self._get_bars_from_auto_order(request=request)

    def _get_bars_from_explicit_provider(
        self,
        *,
        request: BarRequest,
        source: str,
    ) -> pd.DataFrame:
        provider_name = self._normalize_source(source)
        provider = self._routes.get(provider_name)

        if provider is None:
            raise ValueError(
                f"bar provider is not registered: {provider_name}"
            )

        try:
            df = self._call_provider_get_bars(provider, request)
        except Exception as exc:
            self._record_provider_failure(
                provider_name=provider_name,
                frequency=request.frequency,
                exc=exc,
            )
            raise

        self._record_provider_success(
            provider_name=provider_name,
            frequency=request.frequency,
        )

        return df

    def _get_bars_from_auto_order(
        self,
        *,
        request: BarRequest,
    ) -> pd.DataFrame:
        errors: list[str] = []
        attempted_provider_count = 0
        unavailable_provider_count = 0

        for raw_provider_name in self._provider_order:
            provider_name = self._normalize_source(raw_provider_name)
            provider = self._routes.get(provider_name)

            if provider is None:
                errors.append(f"{provider_name}: provider not registered")
                continue

            if not self._provider_supports_frequency(
                provider, request.frequency
            ):
                errors.append(
                    f"{provider_name}: unsupported frequency {request.frequency}"
                )
                continue

            if not self._provider_is_available(
                provider_name, request.frequency
            ):
                unavailable_provider_count += 1
                errors.append(f"{provider_name}: provider unavailable")
                continue

            attempted_provider_count += 1

            try:
                df = self._call_provider_get_bars(provider, request)
            except Exception as exc:
                self._record_provider_failure(
                    provider_name=provider_name,
                    frequency=request.frequency,
                    exc=exc,
                )
                errors.append(f"{provider_name}: {exc}")
                continue

            if df is not None and not df.empty:
                self._record_provider_success(
                    provider_name=provider_name,
                    frequency=request.frequency,
                )
                return df

            errors.append(f"{provider_name}: empty result")

        message = "; ".join(errors)

        if attempted_provider_count == 0 and unavailable_provider_count > 0:
            raise NoBarProviderAvailableError(
                f"no bar provider available for frequency={request.frequency}: {message}"
            )

        raise AllBarProvidersFailedError(
            f"all bar providers failed for source='auto': {message}"
        )

    def _coerce_bar_request(
        self,
        *,
        args: Sequence[Any],
        request: Optional[BarRequest],
        kwargs: dict[str, Any],
    ) -> BarRequest:
        if request is not None:
            return request
        if args:
            if len(args) == 1 and isinstance(args[0], BarRequest):
                return args[0]
            positional_names = ["symbol", "frequency", "start", "end"]
            for name, value in zip(positional_names, args):
                kwargs.setdefault(name, value)
        if "symbol" not in kwargs:
            raise TypeError("missing required argument: symbol")
        kwargs.setdefault("frequency", "1d")
        kwargs.setdefault("start", None)
        kwargs.setdefault("end", None)
        return self._build_bar_request_compat(kwargs)

    def _build_bar_request_compat(
        self, values: dict[str, Any]
    ) -> BarRequest:
        allowed_values = {
            "symbol": values.get("symbol"),
            "frequency": values.get("frequency", "1d"),
            "start": values.get("start"),
            "end": values.get("end"),
            "adjust": values.get("adjust"),
            "force_refresh": values.get("force_refresh"),
            "update_latest": values.get("update_latest"),
            "extra": values.get("extra"),
        }
        try:
            signature = inspect.signature(BarRequest)
            params = set(signature.parameters.keys())
            filtered = {
                k: v for k, v in allowed_values.items() if k in params
            }
            return BarRequest(**filtered)
        except TypeError:
            return BarRequest(
                symbol=allowed_values["symbol"],
                frequency=allowed_values["frequency"],
                start=allowed_values["start"],
                end=allowed_values["end"],
            )

    def _call_provider_get_bars(
        self, provider: Any, request: BarRequest
    ) -> pd.DataFrame:
        get_bars = getattr(provider, "get_bars")
        request_kwargs = self._request_to_old_api_kwargs(request)
        try:
            signature = inspect.signature(get_bars)
            parameters = signature.parameters
            accepts_request = "request" in parameters
            accepts_var_kwargs = any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in parameters.values()
            )
            if accepts_request:
                return get_bars(request=request)
            if accepts_var_kwargs:
                return get_bars(**request_kwargs)
            accepted = set(parameters.keys())
            filtered_kwargs = {
                key: value
                for key, value in request_kwargs.items()
                if key in accepted
            }
            return get_bars(**filtered_kwargs)
        except (TypeError, ValueError):
            try:
                return get_bars(request=request)
            except TypeError:
                return get_bars(**request_kwargs)

    def _request_to_old_api_kwargs(
        self, request: BarRequest
    ) -> dict[str, Any]:
        result = {
            "symbol": getattr(request, "symbol"),
            "frequency": getattr(request, "frequency", "1d"),
            "start": getattr(request, "start", None),
            "end": getattr(request, "end", None),
            "adjust": getattr(request, "adjust", None),
            "force_refresh": getattr(request, "force_refresh", None),
            "update_latest": getattr(request, "update_latest", None),
        }
        return {
            key: value
            for key, value in result.items()
            if value is not None
        }

    def _routes_from_providers(
        self, providers: Iterable[Any]
    ) -> list[BarProviderRoute]:
        routes: list[BarProviderRoute] = []
        for provider in providers:
            if isinstance(provider, BarProviderRoute):
                routes.append(provider)
                continue
            name = getattr(provider, "name", None)
            if not name:
                raise ValueError("provider must have a name attribute")
            obj = type(
                "_Route", (), {"name": name, "provider": provider}
            )()
            routes.append(obj)
        return routes

    def _normalize_providers(
        self, providers: Sequence[Any]
    ) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for provider in providers:
            name = getattr(provider, "name", None)
            if not name:
                raise ValueError("provider must have a name attribute")
            result[str(name).strip().lower()] = provider
        return result
    def _normalize_routes(
        self, routes: Sequence[Any]
    ) -> dict[str, Any]:
        normalized: dict[str, Any] = {}
        for route in routes:
            if isinstance(route, BarProviderRoute):
                name = route.name
                provider = route.provider
            else:
                name = getattr(route, "name", None)
                provider = getattr(route, "provider", None)
                if provider is None:
                    provider = route
                if not name:
                    name = getattr(provider, "name", None)
            if not name:
                raise ValueError("bar provider route must have a name")
            normalized[str(name).strip().lower()] = provider
        return normalized

    def _provider_is_available(
        self,
        provider_name: str,
        frequency: str,
    ) -> bool:
        health = self._health_registry

        is_available = getattr(health, "is_available", None)
        if callable(is_available):
            try:
                return bool(is_available(provider_name, frequency))
            except TypeError:
                return bool(is_available(provider_name))

        is_healthy = getattr(health, "is_healthy", None)
        if callable(is_healthy):
            try:
                return bool(is_healthy(provider_name, frequency))
            except TypeError:
                return bool(is_healthy(provider_name))

        return True

    def _record_provider_success(
        self,
        *,
        provider_name: str,
        frequency: str,
    ) -> None:
        record_success = getattr(
            self._health_registry, "record_success", None
        )

        if not callable(record_success):
            return

        try:
            record_success(provider_name, frequency)
            return
        except TypeError:
            pass

        record_success(provider_name)

    def _record_provider_failure(
        self,
        *,
        provider_name: str,
        frequency: str,
        exc: Exception,
    ) -> None:
        record_failure = getattr(
            self._health_registry, "record_failure", None
        )

        if not callable(record_failure):
            return

        try:
            record_failure(provider_name, frequency, exc)
            return
        except TypeError:
            pass

        try:
            record_failure(provider_name, frequency)
            return
        except TypeError:
            pass

        try:
            record_failure(provider_name, exc)
            return
        except TypeError:
            pass

        record_failure(provider_name)

    def _provider_supports_frequency(
        self,
        provider: Any,
        frequency: str,
    ) -> bool:
        supports_frequency = getattr(provider, "supports_frequency", None)

        if callable(supports_frequency):
            return bool(supports_frequency(frequency))

        return True

    def _normalize_source(self, source: Any) -> str:
        if source is None:
            return "auto"

        return str(source).strip().lower()

