path = r'D:\Workspace\Projects\Project_006_A_gp\DataHub_V1\src\providers\akshare_bar_provider.py'

content = @'
from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Callable, Iterable, Optional

import pandas as pd

from src.providers.bars_base import (
    BarProvider,
    BarProviderError,
    BarRequest,
    UnsupportedBarFrequencyError,
    validate_and_normalize_bar_dataframe,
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

    当前第 18 步范围：
    1. 支持 A 股日线 / 周线 / 月线。
    2. 使用 ak.stock_zh_a_hist。
    3. 支持 fake client 注入，mock 测试不联网。
    4. 输出统一 BarProvider schema。
    5. 暂时不接管 DataHub 默认行情源。
    """

    supported_frequencies = frozenset({"1d", "1w", "1mo"})

    _FREQUENCY_TO_AKSHARE_PERIOD = {
        "1d": "daily",
        "1w": "weekly",
        "1mo": "monthly",
    }

    _DATE_COLUMNS = ("日期", "date", "trade_date", "datetime")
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

    def get_bars(self, request: BarRequest) -> pd.DataFrame:
        frequency = self._normalize_frequency(self._request_get(request, "frequency"))

        if frequency not in self.supported_frequencies:
            raise UnsupportedBarFrequencyError(
                f"AkShareBarProvider does not support frequency={frequency!r}. "
                f"Supported frequencies: {sorted(self.supported_frequencies)}"
            )

        symbol = self._request_get(request, "symbol")
        start = self._request_get_any(request, ("start", "start_date"), default=None)
        end = self._request_get_any(request, ("end", "end_date"), default=None)

        adjust = self._request_get(request, "adjust", default=None)

        return self._query_bars(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            adjust=adjust,
        )

    def fetch_bars(self, request: BarRequest) -> pd.DataFrame:
        """
        Alias for routers or tests that use fetch_bars(request).
        """
        return self.get_bars(request)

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

        query_func = getattr(client, "stock_zh_a_hist", None)
        if not callable(query_func):
            raise AkShareClientUnavailableError(
                "AkShare client must expose callable stock_zh_a_hist(...)."
            )

        ak_symbol = self._to_akshare_symbol(symbol)
        period = self._FREQUENCY_TO_AKSHARE_PERIOD[frequency]
        start_date = self._to_akshare_date(start, default="19900101")
        end_date = self._to_akshare_date(end, default=self._today_yyyymmdd())
        adjust_value = self._normalize_adjust(adjust)

        try:
            raw = self._call_stock_zh_a_hist(
                query_func=query_func,
                symbol=ak_symbol,
                period=period,
                start_date=start_date,
                end_date=end_date,
                adjust=adjust_value,
            )
        except Exception as exc:
            raise AkShareQueryError(
                f"AkShare stock_zh_a_hist query failed for "
                f"symbol={symbol!r}, frequency={frequency!r}, "
                f"start={start!r}, end={end!r}."
            ) from exc

        return self._normalize_raw_dataframe(
            raw,
            original_symbol=str(symbol),
        )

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

    def _normalize_frequency(self, frequency: str) -> str:
        return str(frequency).strip().lower()

    def _normalize_adjust(self, adjust: object) -> str:
        if adjust is None:
            return ""
        return str(adjust).strip().lower()

    def _to_akshare_symbol(self, symbol: str) -> str:
        """
        Convert internal symbol (e.g. 000001.SZ) to akshare symbol (e.g. 000001).
        """
        s = str(symbol).strip()
        if "." in s:
            return s.split(".")[0]
        return s

    def _to_akshare_date(self, date: object, default: str = "") -> str:
        if date is None:
            return default
        if isinstance(date, pd.Timestamp):
            return date.strftime("%Y%m%d")
        return str(date).replace("-", "").replace("/", "")[:8].ljust(8, "0")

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

    def _normalize_raw_dataframe(
        self,
        raw: pd.DataFrame,
        original_symbol: str,
    ) -> pd.DataFrame:
        if raw is None or raw.empty:
            return pd.DataFrame()

        df = raw.copy()

        date_col = self._find_column(df, self._DATE_COLUMNS)
        open_col = self._find_column(df, self._OPEN_COLUMNS)
        high_col = self._find_column(df, self._HIGH_COLUMNS)
        low_col = self._find_column(df, self._LOW_COLUMNS)
        close_col = self._find_column(df, self._CLOSE_COLUMNS)
        volume_col = self._find_column(df, self._VOLUME_COLUMNS)
        amount_col = self._find_column(df, self._AMOUNT_COLUMNS)

        if date_col is None:
            raise AkShareBarSchemaError(
                f"No date column found in akshare response. "
                f"Columns: {list(df.columns)}"
            )

        df = df.rename(columns={
            date_col: "datetime",
            open_col: "open",
            high_col: "high",
            low_col: "low",
            close_col: "close",
            volume_col: "volume",
            amount_col: "amount",
        })

        df["datetime"] = pd.to_datetime(df["datetime"])
        df["symbol"] = original_symbol
        df["market"] = self._infer_market(original_symbol)
        df["freq"] = "1d"
        df["source"] = self.source
        df["adjust"] = "qfq" if self._normalize_adjust(
            getattr(self, '_last_adjust', None)
        ) in ("qfq", "1", "2") else "none"

        return validate_and_normalize_bar_dataframe(df, source=self.source)

    @staticmethod
    def _find_column(df: pd.DataFrame, candidates: tuple[str, ...]) -> Optional[str]:
        for c in candidates:
            if c in df.columns:
                return c
        return None

    @staticmethod
    def _infer_market(symbol: str) -> str:
        s = str(symbol).strip()
        if s.startswith(("6", "9")):
            return "SH"
        elif s.startswith(("0", "1", "2", "3")):
            return "SZ"
        elif s.startswith("8") or s.startswith("4"):
            return "BJ"
        return "SZ"

    @staticmethod
    def _request_get(request: BarRequest, key: str, default=None) -> Any:
        val = getattr(request, key, None)
        if val is None:
            val = request.kwargs.get(key, default) if hasattr(request, "kwargs") and request.kwargs else default
        return val

    @staticmethod
    def _request_get_any(
        request: BarRequest,
        keys: Iterable[str],
        default=None,
    ) -> Any:
        for key in keys:
            val = AkShareBarProvider._request_get(request, key, default=None)
            if val is not None:
                return val
        return default
'@

Set-Content -Path  -Value  -Encoding utf8
Write-Output "Created akshare_bar_provider.py"
