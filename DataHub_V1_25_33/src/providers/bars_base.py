# src/providers/bars_base.py

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar, Iterable

import pandas as pd

from src.frequency import normalize_freq
from src.providers.errors import ProviderError

BAR_OUTPUT_COLUMNS: list[str] = [
    "symbol",
    "datetime",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "source",
]


REQUIRED_BAR_COLUMNS: list[str] = [
    "symbol",
    "datetime",
    "open",
    "high",
    "low",
    "close",
    "volume",
]


NUMERIC_BAR_COLUMNS: list[str] = [
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
]


class BarProviderError(ProviderError):
    """Base exception for bar providers."""


class UnsupportedBarFrequencyError(BarProviderError):
    """Raised when a provider does not support the requested frequency."""


class BarSchemaError(BarProviderError):
    """Raised when provider output does not match the standard bar schema."""


@dataclass(frozen=True)
class BarRequest:
    """
    Standard request object for bar data.

    Internal symbol format should use DataHub standard symbol, for example:
    000001.SZ
    600519.SH
    """

    symbol: str
    frequency: str
    start: str | pd.Timestamp
    end: str | pd.Timestamp
    adjust: str | None = None

    def __post_init__(self) -> None:
        symbol = str(self.symbol).strip().upper()
        frequency = normalize_freq(self.frequency)

        start_ts = pd.Timestamp(self.start)
        end_ts = pd.Timestamp(self.end)

        if not symbol:
            raise ValueError("symbol cannot be empty")

        if not frequency:
            raise ValueError("frequency cannot be empty")

        if pd.isna(start_ts):
            raise ValueError("start cannot be NaT")

        if pd.isna(end_ts):
            raise ValueError("end cannot be NaT")

        if start_ts > end_ts:
            raise ValueError(f"start cannot be greater than end: {start_ts} > {end_ts}")

        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "frequency", frequency)
        object.__setattr__(self, "start", start_ts)
        object.__setattr__(self, "end", end_ts)


def validate_and_normalize_bar_dataframe(
    df: pd.DataFrame,
    *,
    request: BarRequest,
    source: str,
    output_columns: Iterable[str] = BAR_OUTPUT_COLUMNS,
) -> pd.DataFrame:
    """
    Validate and normalize provider output.

    Provider raw output must contain at least:
    symbol, datetime, open, high, low, close, volume

    The function will:
    1. validate required columns
    2. fill missing amount
    3. fill source
    4. normalize datetime
    5. convert numeric fields
    6. filter by request range
    7. drop duplicated symbol + datetime
    8. sort by symbol + datetime
    9. return standard columns first
    """

    if df is None:
        raise BarSchemaError("bar dataframe cannot be None")

    if not isinstance(df, pd.DataFrame):
        raise BarSchemaError(f"provider output must be pandas DataFrame, got {type(df)!r}")

    result = df.copy()

    if result.empty:
        return pd.DataFrame(columns=list(output_columns))

    missing = [col for col in REQUIRED_BAR_COLUMNS if col not in result.columns]
    if missing:
        raise BarSchemaError(f"bar dataframe missing required columns: {missing}")

    if "amount" not in result.columns:
        result["amount"] = pd.NA

    if "source" not in result.columns:
        result["source"] = source

    result["symbol"] = result["symbol"].astype(str).str.strip().str.upper()
    result["datetime"] = pd.to_datetime(result["datetime"], errors="coerce")

    if result["datetime"].isna().any():
        bad_count = int(result["datetime"].isna().sum())
        raise BarSchemaError(f"bar dataframe contains invalid datetime values: {bad_count}")

    for col in NUMERIC_BAR_COLUMNS:
        if col in result.columns:
            result[col] = pd.to_numeric(result[col], errors="coerce")

    required_numeric = ["open", "high", "low", "close", "volume"]
    for col in required_numeric:
        if result[col].isna().any():
            bad_count = int(result[col].isna().sum())
            raise BarSchemaError(f"bar dataframe contains invalid numeric values in {col}: {bad_count}")

    # Extend end to end-of-day if datetime has time component > 00:00:00
    end_ts = request.end
    if isinstance(end_ts, pd.Timestamp) and end_ts.time() == pd.Timestamp("00:00:00").time():
        end_ts = end_ts.replace(hour=23, minute=59, second=59, microsecond=999999)

    result = result[
        (result["symbol"] == request.symbol)
        & (result["datetime"] >= request.start)
        & (result["datetime"] <= end_ts)
    ].copy()

    result = result.drop_duplicates(
        subset=["symbol", "datetime"],
        keep="last",
    )

    result = result.sort_values(["symbol", "datetime"]).reset_index(drop=True)

    ordered_columns = list(output_columns)
    extra_columns = [col for col in result.columns if col not in ordered_columns]

    return result[ordered_columns + extra_columns]


class BarProvider(ABC):
    """
    Abstract base class for all bar data providers.

    Every concrete provider should:
    1. declare name
    2. declare supported_frequencies
    3. implement _get_bars()
    4. return a DataFrame that can pass validate_and_normalize_bar_dataframe()
    """

    name: ClassVar[str] = "base"
    supported_frequencies: ClassVar[set[str]] = set()

    def supports(self, frequency: str) -> bool:
        try:
            normalized = normalize_freq(frequency)
        except ValueError:
            return False
        return normalized in self.supported_frequencies

    def get_bars(
        self,
        symbol: str,
        frequency: str,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        adjust: str | None = None,
    ) -> pd.DataFrame:
        request = BarRequest(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )
        return self.fetch_bars(request)

    def fetch_bars(self, request: BarRequest) -> pd.DataFrame:
        """Fetch and normalize bars using the canonical request contract."""
        if not isinstance(request, BarRequest):
            raise TypeError(
                "request must be BarRequest, "
                f"got {type(request)!r}"
            )

        if not self.supports(request.frequency):
            raise UnsupportedBarFrequencyError(
                f"{self.name} does not support frequency: {request.frequency}"
            )

        raw = self._get_bars(request)

        return validate_and_normalize_bar_dataframe(
            raw,
            request=request,
            source=self.name,
        )

    @abstractmethod
    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        """
        Fetch raw bar data from concrete provider.

        Concrete implementation may call BaoStock, AKShare, Tushare,
        mootdx, pytdx, local cache, or existing DataHub logic.
        """

    def close(self) -> None:
        """Release provider resources if needed."""
        return None
