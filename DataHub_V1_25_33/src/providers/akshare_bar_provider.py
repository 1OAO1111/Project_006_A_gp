from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Callable, Iterable, Optional

import pandas as pd

from src.providers.bars_base import (
    BAR_OUTPUT_COLUMNS,
    BarProvider,
    BarProviderError,
    BarRequest,
    UnsupportedBarFrequencyError,
    validate_and_normalize_bar_dataframe,
)
from src.providers.errors import (
    ProviderAuthenticationError,
    ProviderConnectionError,
    ProviderDataError,
    ProviderError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

AKSHARE_BAR_PROVIDER_SOURCE = "akshare"


class AkShareBarProviderError(BarProviderError):
    """Base error for AkShareBarProvider."""


class AkShareClientUnavailableError(AkShareBarProviderError):
    """Raised when akshare cannot be imported or no compatible client is available."""


class AkShareQueryError(AkShareBarProviderError):
    """Raised when akshare query fails."""


class AkShareBarSchemaError(AkShareBarProviderError):
    """Raised when akshare returns invalid bar data."""


class AkShareUnsupportedSymbolError(AkShareBarProviderError):
    """Raised when symbol cannot be converted to akshare A-share symbol."""


class AkShareBarProvider(BarProvider):
    """
    AkShare A-share bar provider.

    25.35.1 范围：
    1. 支持 A 股 1m / 5m / 15m / 30m / 60m 分钟线。
    2. 支持 A 股日线 / 周线 / 月线。
    3. 分钟线使用 ak.stock_zh_a_hist_min_em。
    4. 日周月线使用 ak.stock_zh_a_hist。
    5. 支持 fake client 注入，mock 测试不联网。
    6. 输出统一 BarProvider schema。
    """

    supported_frequencies = frozenset(
        {"1m", "5m", "15m", "30m", "60m", "1d", "1w", "1mo"}
    )

    _MINUTE_FREQUENCY_TO_AKSHARE_PERIOD = {
        "1m": "1",
        "5m": "5",
        "15m": "15",
        "30m": "30",
        "60m": "60",
    }

    _FREQUENCY_TO_AKSHARE_PERIOD = {
        "1d": "daily",
        "1w": "weekly",
        "1mo": "monthly",
    }

    _DATE_COLUMNS = ("时间", "日期", "date", "trade_date", "datetime")
    _OPEN_COLUMNS = ("开盘", "open")
    _HIGH_COLUMNS = ("最高", "high")
    _LOW_COLUMNS = ("最低", "low")
    _CLOSE_COLUMNS = ("收盘", "close")
    _VOLUME_COLUMNS = ("成交量", "volume", "vol")
    _AMOUNT_COLUMNS = ("成交额", "amount", "turnover")

    def __init__(
        self,
        *,
        client: Optional[Any] = None,
        source: str = AKSHARE_BAR_PROVIDER_SOURCE,
    ) -> None:
        self.client = client
        self.source = source
        self.name = source

    def close(self) -> None:
        """
        AkShare itself does not require closing.
        Keep this method for BarProvider lifecycle compatibility.
        """
        return None

    def supports_frequency(self, frequency: str) -> bool:
        return self._normalize_frequency(frequency) in self.supported_frequencies

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        """
        Abstract method implementation for BarProvider.

        Called by parent BarProvider.get_bars(symbol, frequency, start, end, adjust)
        which first builds a BarRequest from the positional args.
        """
        frequency = self._normalize_frequency(request.frequency)

        if frequency not in self.supported_frequencies:
            raise UnsupportedBarFrequencyError(
                f"AkShareBarProvider does not support frequency={frequency!r}. "
                f"Supported frequencies: {sorted(self.supported_frequencies)}"
            )

        symbol = request.symbol
        start = request.start
        end = request.end
        adjust = request.adjust

        return self._query_bars(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )

    def fetch_bars(self, request: BarRequest) -> pd.DataFrame:
        """Fetch bars through the canonical BarProvider request contract."""
        return super().fetch_bars(request)

    def get_bars(
        self,
        symbol: str | BarRequest,
        frequency: str | None = None,
        start: object = None,
        end: object = None,
        adjust: str | None = None,
    ) -> pd.DataFrame:
        """Support both the canonical argument API and legacy BarRequest calls."""
        if isinstance(symbol, BarRequest):
            return self.fetch_bars(symbol)
        if frequency is None:
            raise TypeError("frequency is required")
        return super().get_bars(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )

    def _query_bars(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        adjust: object = None,
    ) -> pd.DataFrame:
        client = self._get_client()
        ak_symbol = self._to_akshare_symbol(symbol)
        adjust_value = self._normalize_adjust(adjust)

        try:
            if frequency in self._MINUTE_FREQUENCY_TO_AKSHARE_PERIOD:
                raw = self._query_minute_bars(
                    client=client,
                    symbol=ak_symbol,
                    frequency=frequency,
                    start=start,
                    end=end,
                    adjust=adjust_value,
                )
            else:
                raw = self._query_period_bars(
                    client=client,
                    symbol=ak_symbol,
                    frequency=frequency,
                    start=start,
                    end=end,
                    adjust=adjust_value,
                )
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate_akshare_error(exc) from exc

        return self._normalize_raw_dataframe(
            raw,
            original_symbol=str(symbol),
        )

    def _query_minute_bars(
        self,
        *,
        client: Any,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        adjust: str,
    ) -> pd.DataFrame:
        query_func = getattr(client, "stock_zh_a_hist_min_em", None)
        if not callable(query_func):
            raise AkShareClientUnavailableError(
                "AkShare client must expose callable "
                "stock_zh_a_hist_min_em(...)."
            )

        if frequency == "1m" and adjust:
            raise ProviderRequestError(
                "AkShare 1m bars do not support qfq/hfq adjustment; "
                "use adjust=None or adjust='raw'."
            )

        return self._call_stock_zh_a_hist_min_em(
            query_func=query_func,
            symbol=symbol,
            period=self._MINUTE_FREQUENCY_TO_AKSHARE_PERIOD[frequency],
            start_date=self._to_akshare_datetime(start),
            end_date=self._to_akshare_datetime(end),
            adjust=adjust,
        )

    def _query_period_bars(
        self,
        *,
        client: Any,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        adjust: str,
    ) -> pd.DataFrame:
        query_func = getattr(client, "stock_zh_a_hist", None)
        if not callable(query_func):
            raise AkShareClientUnavailableError(
                "AkShare client must expose callable stock_zh_a_hist(...)."
            )

        return self._call_stock_zh_a_hist(
            query_func=query_func,
            symbol=symbol,
            period=self._FREQUENCY_TO_AKSHARE_PERIOD[frequency],
            start_date=self._to_akshare_date(start, default="19900101"),
            end_date=self._to_akshare_date(
                end,
                default=self._today_yyyymmdd(),
            ),
            adjust=adjust,
        )

    def _translate_akshare_error(self, exc: Exception) -> Exception:
        """Translate raw AkShare/HTTP failures into unified provider errors."""
        message = str(exc)
        lowered = message.lower()
        if "429" in lowered or "rate limit" in lowered or "too many requests" in lowered:
            return ProviderRateLimitError(message)
        if "timeout" in lowered or "timed out" in lowered:
            return ProviderTimeoutError(message)
        if "401" in lowered or "403" in lowered or "unauthorized" in lowered:
            return ProviderAuthenticationError(message)
        if "connection" in lowered or "connect" in lowered:
            return ProviderConnectionError(message)
        if "network" in lowered or "remote" in lowered:
            return ProviderConnectionError(message)
        if any(code in lowered for code in ("500", "502", "503", "504")):
            return ProviderUnavailableError(message)
        return ProviderResponseError(message)

    def _get_client(self) -> Any:
        if self.client is not None:
            return self.client

        try:
            import akshare as _ak
            return _ak
        except ImportError as exc:
            raise AkShareClientUnavailableError(
                "akshare is not installed. Install with: pip install -U akshare"
            ) from exc

    def _normalize_frequency(self, frequency: object) -> str:
        if frequency is None:
            return "1d"

        from src.frequency import normalize_freq

        try:
            return normalize_freq(str(frequency))
        except ValueError:
            return str(frequency).strip().lower()

    def _normalize_adjust(self, adjust: object) -> str:
        if adjust is None:
            return ""

        text = str(adjust).strip().lower()

        if text in {"", "none", "raw", "no", "unadjusted"}:
            return ""

        if text in {"qfq", "front", "forward"}:
            return "qfq"

        if text in {"hfq", "back", "backward"}:
            return "hfq"

        raise AkShareBarProviderError(
            f"Unsupported AkShare adjust value: {adjust!r}. "
            "Supported values: raw/none, qfq/front, hfq/back."
        )

    def _to_akshare_symbol(self, symbol: object) -> str:
        if symbol is None:
            raise AkShareUnsupportedSymbolError("symbol is required.")

        text = str(symbol).strip()

        # 000001.SZ / 600000.SH
        match = re.fullmatch(r"(\d{6})\.(SZ|SH|BJ)", text, flags=re.IGNORECASE)
        if match:
            return match.group(1)

        # sz.000001 / sh.600000 / bj.430047
        match = re.fullmatch(r"(sz|sh|bj)\.(\d{6})", text, flags=re.IGNORECASE)
        if match:
            return match.group(2)

        # plain six-digit code
        if re.fullmatch(r"\d{6}", text):
            return text

        raise AkShareUnsupportedSymbolError(
            f"Cannot convert symbol={symbol!r} to AkShare A-share symbol."
        )

    def _to_akshare_date(self, value: object, *, default: str) -> str:
        if value is None or value == "":
            return default

        if isinstance(value, pd.Timestamp):
            return value.strftime("%Y%m%d")

        if isinstance(value, (_dt.date, _dt.datetime)):
            return value.strftime("%Y%m%d")

        text = str(value).strip()

        if re.fullmatch(r"\d{8}", text):
            return text

        parsed = pd.to_datetime(text, errors="coerce")
        if pd.isna(parsed):
            raise AkShareBarProviderError(
                f"Cannot convert date value to AkShare YYYYMMDD format: {value!r}"
            )

        return pd.Timestamp(parsed).strftime("%Y%m%d")

    def _to_akshare_datetime(self, value: object) -> str:
        parsed = pd.to_datetime(value, errors="coerce")
        if pd.isna(parsed):
            raise AkShareBarProviderError(
                "Cannot convert datetime value to AkShare "
                f"YYYY-MM-DD HH:MM:SS format: {value!r}"
            )
        return pd.Timestamp(parsed).strftime("%Y-%m-%d %H:%M:%S")

    def _today_yyyymmdd(self) -> str:
        return _dt.date.today().strftime("%Y%m%d")

    def _call_stock_zh_a_hist(
        self,
        query_func: Callable,
        symbol: str,
        period: str,
        start_date: str,
        end_date: str,
        adjust: str,
    ) -> pd.DataFrame:
        kwargs: dict[str, Any] = {
            "symbol": symbol,
            "period": period,
            "start_date": start_date,
            "end_date": end_date,
        }
        if adjust:
            kwargs["adjust"] = adjust
        return query_func(**kwargs)

    def _call_stock_zh_a_hist_min_em(
        self,
        query_func: Callable,
        symbol: str,
        period: str,
        start_date: str,
        end_date: str,
        adjust: str,
    ) -> pd.DataFrame:
        return query_func(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            period=period,
            adjust=adjust,
        )

    def _normalize_raw_dataframe(
        self,
        raw: pd.DataFrame,
        original_symbol: str,
    ) -> pd.DataFrame:
        if raw is None or raw.empty:
            return pd.DataFrame()

        df = raw.copy()

        date_col = self._find_column(df, self._DATE_COLUMNS, required=True)
        open_col = self._find_column(df, self._OPEN_COLUMNS, required=True)
        high_col = self._find_column(df, self._HIGH_COLUMNS, required=True)
        low_col = self._find_column(df, self._LOW_COLUMNS, required=True)
        close_col = self._find_column(df, self._CLOSE_COLUMNS, required=True)
        volume_col = self._find_column(df, self._VOLUME_COLUMNS, required=False)
        amount_col = self._find_column(df, self._AMOUNT_COLUMNS, required=False)

        rename_map = {
            date_col: "datetime",
            open_col: "open",
            high_col: "high",
            low_col: "low",
            close_col: "close",
        }
        if volume_col:
            rename_map[volume_col] = "volume"
        if amount_col:
            rename_map[amount_col] = "amount"

        df = df.rename(columns=rename_map)

        df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
        if df["datetime"].isna().any():
            bad_count = int(df["datetime"].isna().sum())
            raise AkShareBarSchemaError(
                f"Failed to parse {bad_count} datetime values from akshare response."
            )

        df["symbol"] = original_symbol
        df["source"] = self.source

        if "amount" not in df.columns:
            df["amount"] = pd.NA
        if "volume" not in df.columns:
            df["volume"] = pd.NA

        # Normalize numeric types
        for col in ("open", "high", "low", "close", "volume", "amount"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # Sort and deduplicate
        df = df.sort_values("datetime")
        df = df.drop_duplicates(subset=["symbol", "datetime"], keep="last")
        df = df.reset_index(drop=True)

        if df.empty:
            # Empty result after normalization is valid -- request succeeded but no bars found
            return pd.DataFrame(columns=BAR_OUTPUT_COLUMNS)

        # Build a BarRequest for validation
        validation_request = BarRequest(
            symbol=original_symbol,
            frequency="1d",
            start=df["datetime"].min(),
            end=df["datetime"].max(),
        )

        try:
            return validate_and_normalize_bar_dataframe(
                df,
                request=validation_request,
                source=self.source,
                output_columns=BAR_OUTPUT_COLUMNS,
            )
        except ValueError as exc:
            raise ProviderDataError(str(exc)) from exc


    def _find_column(
        self,
        df: pd.DataFrame,
        candidates: Iterable[str],
        *,
        required: bool,
    ) -> Optional[str]:
        existing = {str(col).strip(): col for col in df.columns}

        for candidate in candidates:
            if candidate in existing:
                return existing[candidate]

        lower_existing = {str(col).strip().lower(): col for col in df.columns}
        for candidate in candidates:
            key = candidate.strip().lower()
            if key in lower_existing:
                return lower_existing[key]

        if required:
            raise AkShareBarSchemaError(
                f"AkShare DataFrame missing required column. "
                f"Expected one of: {list(candidates)}; got columns: {list(df.columns)}"
            )

        return None

    @staticmethod
    def _request_get(
        request: BarRequest,
        name: str,
        *,
        default: object = None,
    ) -> Any:
        return getattr(request, name, default)

    @staticmethod
    def _request_get_any(
        request: BarRequest,
        names: Iterable[str],
        *,
        default: object = None,
    ) -> Any:
        for name in names:
            value = getattr(request, name, None)
            if value is not None:
                return value
        return default
