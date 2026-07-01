# src/providers/bar_provider_router.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from src.providers.bars_base import (
    BarProvider,
    UnsupportedBarFrequencyError,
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
    """
    Route result for one bar request.

    Attributes
    ----------
    source:
        Requested source. Usually "auto" or an explicit provider name.

    frequency:
        Normalized frequency.

    provider_name:
        Selected provider name.
    """

    source: str
    frequency: str
    provider_name: str


class BarProviderRouter:
    """
    Static router for BarProvider instances.

    Responsibilities:
    1. Register multiple BarProvider objects.
    2. Select provider by explicit source name.
    3. Select the first supported provider when source='auto'.
    4. Keep routing behavior independent from DataHub.get_bars.

    This class does not manage provider health, cooldown, or dynamic scoring.
    Those should be added later in ProviderHealth / HealthAwareBarProviderRouter.
    """

    AUTO_SOURCES = {"auto", "", "none", "null"}

    def __init__(
        self,
        providers: Iterable[BarProvider],
        *,
        provider_order: Iterable[str] | None = None,
    ) -> None:
        self._providers: dict[str, BarProvider] = {}
        self._order: list[str] = []

        for provider in providers:
            self.register(provider)

        if provider_order is not None:
            self._set_provider_order(provider_order)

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

        return provider.get_bars(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )

    def _set_provider_order(self, provider_order: Iterable[str]) -> None:
        normalized_order = [
            self._normalize_source(name)
            for name in provider_order
        ]

        unknown = [
            name
            for name in normalized_order
            if name not in self._providers
        ]

        if unknown:
            raise UnknownBarProviderError(
                f"provider_order contains unknown providers: {unknown}"
            )

        missing = [
            name
            for name in self._order
            if name not in normalized_order
        ]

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
        return str(frequency).strip().lower()
