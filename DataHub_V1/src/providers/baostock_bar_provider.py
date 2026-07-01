# src/providers/baostock_bar_provider.py
from __future__ import annotations

from typing import Any

import pandas as pd

from src.providers.bars_base import BarProvider, BarRequest


class BaoStockBarProviderError(RuntimeError):
    """Base exception for BaoStockBarProvider."""


class BaoStockClientUnavailableError(BaoStockBarProviderError):
    """Raised when baostock package is unavailable."""


class BaoStockQueryError(BaoStockBarProviderError):
    """Raised when baostock query returns an error."""


class BaoStockBarProvider(BarProvider):
    """
    BarProvider implementation for BaoStock.

    This provider is intentionally isolated from DataHub.get_bars.
    It can be tested with an injected fake baostock client before being wired
    into BarProviderRouter / HealthAwareBarProviderRouter.
    """

    name = "baostock"
    supported_frequencies = {"5m", "15m", "30m", "60m", "1d", "1w", "1mo"}

    FIELD_MAP = {
        "5m": "date,time,code,open,high,low,close,volume,amount",
        "15m": "date,time,code,open,high,low,close,volume,amount",
        "30m": "date,time,code,open,high,low,close,volume,amount",
        "60m": "date,time,code,open,high,low,close,volume,amount",
        "1d": "date,code,open,high,low,close,volume,amount",
        "1w": "date,code,open,high,low,close,volume,amount",
        "1mo": "date,code,open,high,low,close,volume,amount",
    }

    FREQUENCY_MAP = {
        "5m": "5",
        "15m": "15",
        "30m": "30",
        "60m": "60",
        "1d": "d",
        "1w": "w",
        "1mo": "m",
    }

    ADJUST_MAP = {
        None: "3",
        "": "3",
        "none": "3",
        "raw": "3",
        "qfq": "2",
        "front": "2",
        "hfq": "1",
        "back": "1",
    }

    def __init__(
        self,
        *,
        baostock_client: Any | None = None,
        auto_login: bool = True,
        auto_logout: bool = True,
    ) -> None:
        self._client = baostock_client
        self._auto_login = auto_login
        self._auto_logout = auto_logout

    def _get_bars(self, request: BarRequest) -> pd.DataFrame:
        client = self._get_client()

        if self._auto_login:
            self._login(client)

        try:
            result = self._query(client, request)
            df = self._result_to_dataframe(result)
            return self._normalize_dataframe(df, request)
        finally:
            if self._auto_login and self._auto_logout:
                self._logout(client)

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client

        try:
            import baostock as bs  # type: ignore[import-not-found]
        except ImportError as exc:
            raise BaoStockClientUnavailableError(
                "baostock package is not installed"
            ) from exc

        self._client = bs
        return self._client

    def _login(self, client: Any) -> None:
        login_result = client.login()

        error_code = str(getattr(login_result, "error_code", "0"))
        error_msg = str(getattr(login_result, "error_msg", ""))

        if error_code != "0":
            raise BaoStockQueryError(f"baostock login failed: {error_msg}")

    def _logout(self, client: Any) -> None:
        logout = getattr(client, "logout", None)

        if callable(logout):
            logout()

    def _query(self, client: Any, request: BarRequest) -> Any:
        frequency = self.FREQUENCY_MAP[request.frequency]
        fields = self.FIELD_MAP[request.frequency]
        adjustflag = self._normalize_adjust(request.adjust)
        code = self._to_baostock_symbol(request.symbol)

        result = client.query_history_k_data_plus(
            code,
            fields,
            start_date=self._to_date_string(request.start),
            end_date=self._to_date_string(request.end),
            frequency=frequency,
            adjustflag=adjustflag,
        )

        error_code = str(getattr(result, "error_code", "0"))
        error_msg = str(getattr(result, "error_msg", ""))

        if error_code != "0":
            raise BaoStockQueryError(f"baostock query failed: {error_msg}")

        return result

    def _result_to_dataframe(self, result: Any) -> pd.DataFrame:
        fields = list(getattr(result, "fields", []))
        rows: list[list[Any]] = []
        while result.next():
            rows.append(list(result.get_row_data()))

        if not rows:
            return pd.DataFrame(columns=fields)

        return pd.DataFrame(rows, columns=fields)

    @classmethod
    def _normalize_adjust(cls, adjust: str | None) -> str:
        normalized = None if adjust is None else str(adjust).strip().lower()

        if normalized not in cls.ADJUST_MAP:
            raise ValueError(f"unsupported baostock adjust: {adjust}")

        return cls.ADJUST_MAP[normalized]

    @staticmethod
    def _to_baostock_symbol(symbol: str) -> str:
        value = str(symbol).strip().lower()

        if value.startswith("sh.") or value.startswith("sz."):
            return value

        if value.endswith(".sh"):
            return f"sh.{value[:6]}"

        if value.endswith(".sz"):
            return f"sz.{value[:6]}"

        if value.startswith(("6", "9")):
            return f"sh.{value[:6]}"

        return f"sz.{value[:6]}"

    @staticmethod
    def _to_date_string(value) -> str:
        if isinstance(value, pd.Timestamp):
            return value.strftime("%Y-%m-%d")
        return str(value)[:10]

    def _normalize_dataframe(self, df: pd.DataFrame, request: BarRequest) -> pd.DataFrame:
        """Convert BaoStock output to standard bar format."""
        if df is None or df.empty:
            return df

        keep_columns = [
            "symbol", "datetime", "open", "high", "low", "close",
            "volume", "amount", "source",
        ]

        result = df.copy()

        if "time" in result.columns:
            result["datetime"] = result["time"].map(self._parse_baostock_time)
        else:
            result["datetime"] = pd.to_datetime(result["date"])

        result["symbol"] = request.symbol
        result["source"] = self.name

        for column in ["open", "high", "low", "close", "volume", "amount"]:
            if column in result.columns:
                result[column] = pd.to_numeric(result[column], errors="coerce")

        available_columns = [col for col in keep_columns if col in result.columns]
        return result[available_columns]

    @staticmethod
    def _parse_baostock_time(value) -> pd.Timestamp:
        text = str(value).strip()

        if len(text) >= 14 and text[:14].isdigit():
            return pd.Timestamp(
                f"{text[0:4]}-{text[4:6]}-{text[6:8]} "
                f"{text[8:10]}:{text[10:12]}:{text[12:14]}"
            )

        return pd.Timestamp(text)

    @staticmethod
    def _to_date_string(value) -> str:
        return pd.Timestamp(value).strftime("%Y-%m-%d")

    def close(self) -> None:
        if self._client is not None:
            self._logout(self._client)
