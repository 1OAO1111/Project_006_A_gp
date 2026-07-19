# src/providers/bar_provider_router.py
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import pandas as pd

from src.frequency import normalize_freq
from src.providers.bars_base import BarProvider, BarRequest, UnsupportedBarFrequencyError
from src.providers.executor import (
    ProviderExecutionStats,
    ProviderExecutor,
    build_provider_executor,
)


class BarProviderRouterError(RuntimeError):
    """Base exception for BarProviderRouter."""


class DuplicateBarProviderError(BarProviderRouterError):
    """Raised when multiple providers use the same provider name."""


class UnknownBarProviderError(BarProviderRouterError):
    """Raised when an explicit provider name is not registered."""


class NoBarProviderAvailableError(BarProviderRouterError):
    """Raised when no provider supports the requested frequency."""


@dataclass(frozen=True)
class BarProviderRoute:
    source: str
    frequency: str
    provider_name: str


class BarProviderRouter:
    AUTO_SOURCES = {"auto", "", "none", "null"}

    def __init__(
        self,
        providers: Iterable[BarProvider],
        *,
        provider_order: Iterable[str] | None = None,
        provider_policies: Mapping[str, Mapping[str, Any]] | None = None,
        executors: Mapping[str, ProviderExecutor] | None = None,
        audit_store: Any | None = None,
    ) -> None:
        self._providers: dict[str, BarProvider] = {}
        self._order: list[str] = []
        self._executors: dict[str, ProviderExecutor] = {}
        for provider in providers:
            self.register(provider)
        if provider_order is not None:
            self._set_provider_order(provider_order)

        policies = provider_policies or {}
        provided_executors = executors or {}
        for name in self._providers:
            executor = provided_executors.get(name)
            if executor is None:
                executor = build_provider_executor(
                    name,
                    policies.get(name),
                    default_max_attempts=3,
                    audit_store=audit_store,
                    default_dataset="bars",
                )
            else:
                if audit_store is not None:
                    executor.set_audit_store(audit_store, default_dataset="bars")
            self._executors[name] = executor

    def set_audit_store(self, audit_store: Any | None) -> None:
        for executor in self._executors.values():
            executor.set_audit_store(audit_store, default_dataset="bars")

    def get_last_execution_stats(
        self,
        provider_name: str,
    ) -> ProviderExecutionStats | None:
        executor = self._executors.get(self._normalize_source(provider_name))
        return None if executor is None else executor.get_last_stats()

    def register(self, provider: BarProvider) -> None:
        if not isinstance(provider, BarProvider):
            raise TypeError(f"provider must be BarProvider, got {type(provider)!r}")
        name = self._normalize_source(provider.name)
        if not name:
            raise ValueError("provider name cannot be empty")
        if name in self._providers:
            raise DuplicateBarProviderError(f"duplicated bar provider name: {name}")
        self._providers[name] = provider
        self._order.append(name)

    def names(self) -> list[str]:
        return list(self._order)

    def get_provider(self, source: str) -> BarProvider:
        name = self._normalize_source(source)
        if name not in self._providers:
            raise UnknownBarProviderError(f"unknown bar provider: {source}")
        return self._providers[name]

    def available_providers(self, frequency: str) -> list[BarProvider]:
        freq = self._normalize_frequency(frequency)
        return [
            self._providers[name]
            for name in self._order
            if self._providers[name].supports(freq)
        ]

    def select_provider(
        self,
        frequency: str,
        *,
        source: str | None = "auto",
    ) -> BarProvider:
        freq = self._normalize_frequency(frequency)
        source_name = self._normalize_auto_source(source)
        if source_name == "auto":
            available = self.available_providers(freq)
            if not available:
                raise NoBarProviderAvailableError(
                    f"no bar provider available for frequency: {freq}"
                )
            return available[0]
        provider = self.get_provider(source_name)
        if not provider.supports(freq):
            raise UnsupportedBarFrequencyError(
                f"{provider.name} does not support frequency: {freq}"
            )
        return provider

    def route(
        self,
        frequency: str,
        *,
        source: str | None = "auto",
    ) -> BarProviderRoute:
        freq = self._normalize_frequency(frequency)
        source_name = self._normalize_auto_source(source)
        provider = self.select_provider(freq, source=source_name)
        return BarProviderRoute(
            source=source_name,
            frequency=freq,
            provider_name=provider.name,
        )

    def get_bars(
        self,
        symbol: str,
        frequency: str,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        *,
        source: str | None = "auto",
        adjust: str | None = None,
    ) -> pd.DataFrame:
        provider = self.select_provider(frequency, source=source)
        provider_name = self._normalize_source(provider.name)
        request = BarRequest(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )
        frame, _stats = self._call_provider(
            provider_name,
            lambda: provider.fetch_bars(request),
            request=request,
        )
        return frame

    def _call_provider(
        self,
        provider_name: str,
        call,
        *,
        request: BarRequest | None = None,
    ) -> tuple[pd.DataFrame, ProviderExecutionStats]:
        request_params = None
        if request is not None:
            request_params = {
                "symbol": request.symbol,
                "frequency": request.frequency,
                "start": request.start,
                "end": request.end,
                "adjust": request.adjust,
            }
        return self._executors[provider_name].execute(
            operation="fetch_bars",
            call=call,
            dataset="bars",
            request_params=request_params,
        )

    def _set_provider_order(self, provider_order: Iterable[str]) -> None:
        normalized_order = [self._normalize_source(name) for name in provider_order]
        unknown = [name for name in normalized_order if name not in self._providers]
        if unknown:
            raise UnknownBarProviderError(
                f"provider_order contains unknown providers: {unknown}"
            )
        missing = [name for name in self._order if name not in normalized_order]
        self._order = normalized_order + missing

    @classmethod
    def _normalize_source(cls, source: str | None) -> str:
        if source is None:
            return ""
        return str(source).strip().lower()

    @classmethod
    def _normalize_auto_source(cls, source: str | None) -> str:
        normalized = cls._normalize_source(source)
        if normalized in cls.AUTO_SOURCES:
            return "auto"
        return normalized

    @staticmethod
    def _normalize_frequency(frequency: str) -> str:
        return normalize_freq(frequency)
