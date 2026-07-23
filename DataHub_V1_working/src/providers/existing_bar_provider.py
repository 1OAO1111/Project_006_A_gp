# src/providers/existing_bar_provider.py
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from src.providers.bars_base import BarProvider, BarRequest


ExistingBarFetcher = Callable[..., pd.DataFrame]


class ExistingBarProvider(BarProvider):
    """
    Adapter provider for the current stable DataHub bar fetching logic.

    Purpose:
    1. Keep current get_bars behavior untouched.
    2. Wrap the existing implementation as a BarProvider.
    3. Prepare for future SourceRouter / ProviderRouter integration.

    This provider should be used as a compatibility layer during migration.
    It is not a new data source.
    """

    name = "existing"
    supported_frequencies = {"5m", "1d", "1w", "1mo"}

    def __init__(
        self,
        fetcher: ExistingBarFetcher,
        *,
        fetcher_kwargs: dict[str, Any] | None = None,
        supported_frequencies: set[str] | None = None,
        name: str | None = None,
    ) -> None:
        """
        Parameters
        ----------
        fetcher:
            Existing function or method that fetches bars.

            Expected compatible signature:
                fetcher(symbol, frequency, start, end, **fetcher_kwargs)

            For example:
                h.get_bars

        fetcher_kwargs:
            Extra keyword arguments passed to the existing fetcher.
            Example:
                {"source": "auto"}

        supported_frequencies:
            Optional override for supported frequencies.

        name:
            Optional provider name override.
        """

        if not callable(fetcher):
            raise TypeError("fetcher must be callable")

        self._fetcher = fetcher
        self._fetcher_kwargs = dict(fetcher_kwargs or {})

        if supported_frequencies is not None:
            self.supported_frequencies = {
                str(freq).strip().lower()
                for freq in supported_frequencies
            }

        if name is not None:
            self.name = str(name).strip() or self.name

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        raw = self._fetch_existing_bars(request)

        if raw is None:
            return pd.DataFrame()

        if not isinstance(raw, pd.DataFrame):
            raise TypeError(f"existing fetcher must return DataFrame, got {type(raw)!r}")

        result = raw.copy()

        result = self._ensure_datetime_column(result)

        if "symbol" not in result.columns:
            result["symbol"] = request.symbol

        if "source" not in result.columns:
            result["source"] = self.name

        return result

    def _fetch_existing_bars(self, request: BarRequest) -> pd.DataFrame:
        """
        Call the existing fetcher.

        The current DataHub examples use:
            h.get_bars(symbol, frequency, start, end, source="auto")

        So this adapter calls fetcher positionally for the first four arguments.
        """

        return self._fetcher(
            request.symbol,
            request.frequency,
            request.start,
            request.end,
            **self._fetcher_kwargs,
        )

    @staticmethod
    def _ensure_datetime_column(df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize common existing outputs.

        Supported cases:
        1. Already has datetime column.
        2. Has date column.
        3. Has trade_date column.
        4. Uses DatetimeIndex.
        """

        result = df.copy()

        if "datetime" in result.columns:
            return result

        if "date" in result.columns:
            result = result.rename(columns={"date": "datetime"})
            return result

        if "trade_date" in result.columns:
            result = result.rename(columns={"trade_date": "datetime"})
            return result

        if isinstance(result.index, pd.DatetimeIndex):
            index_name = result.index.name or "datetime"
            result = result.reset_index()
            if index_name != "datetime" and index_name in result.columns:
                result = result.rename(columns={index_name: "datetime"})
            elif "index" in result.columns:
                result = result.rename(columns={"index": "datetime"})
            return result

        return result
