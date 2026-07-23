from __future__ import annotations

from typing import Any

import pandas as pd

from src.daily_bar_store import DAILY_BAR_COLUMNS, DailyBarStore


class BaostockDailyBarProviderError(RuntimeError):
    """Base error for the standalone BaoStock daily-bar provider."""


class BaostockDailyBarLoginError(BaostockDailyBarProviderError):
    pass


class BaostockDailyBarQueryError(BaostockDailyBarProviderError):
    pass


class BaostockDailyBarProvider:
    """Fetch unadjusted/adjusted A-share daily bars from BaoStock.

    A client can be injected for deterministic tests.  The client may be the
    real ``baostock`` module or a fake exposing ``login``, ``logout`` and
    ``query_history_k_data_plus``.
    """

    name = "baostock"
    FIELDS = (
        "date,code,open,high,low,close,preclose,volume,amount,"
        "adjustflag,tradestatus"
    )

    def __init__(
        self,
        baostock_client: Any | None = None,
        *,
        auto_login: bool = True,
        auto_logout: bool = False,
    ) -> None:
        self._client = baostock_client
        self.auto_login = bool(auto_login)
        self.auto_logout = bool(auto_logout)
        self._logged_in = False

    def _get_client(self):
        if self._client is not None:
            return self._client
        try:
            import baostock as bs  # type: ignore
        except ImportError as exc:
            raise BaostockDailyBarProviderError(
                "baostock package is not installed"
            ) from exc
        self._client = bs
        return self._client

    @staticmethod
    def _to_baostock_symbol(symbol: str) -> str:
        value = DailyBarStore._normalize_symbol(symbol)
        code, market = value.split(".", 1)
        return f"{market.lower()}.{code}"

    def login(self) -> None:
        if self._logged_in:
            return
        client = self._get_client()
        result = client.login()
        code = str(getattr(result, "error_code", "0"))
        if code != "0":
            raise BaostockDailyBarLoginError(
                f"baostock login failed: {getattr(result, 'error_msg', '')}"
            )
        self._logged_in = True

    def logout(self) -> None:
        if not self._logged_in:
            return
        client = self._get_client()
        logout = getattr(client, "logout", None)
        if callable(logout):
            logout()
        self._logged_in = False

    @staticmethod
    def _rows_to_frame(result: Any) -> pd.DataFrame:
        fields = list(getattr(result, "fields", []))
        rows: list[list[Any]] = []
        while result.next():
            rows.append(list(result.get_row_data()))
        return pd.DataFrame(rows, columns=fields)

    def fetch_daily_bars(
        self,
        symbol: str,
        start_date,
        end_date,
        *,
        adjustflag: str = "3",
    ) -> pd.DataFrame:
        start_ts = pd.Timestamp(start_date).normalize()
        end_ts = pd.Timestamp(end_date).normalize()
        if start_ts > end_ts:
            raise ValueError("start_date cannot be later than end_date")
        adjustflag = str(adjustflag)
        if adjustflag not in {"1", "2", "3"}:
            raise ValueError("adjustflag must be one of '1', '2', '3'")

        if self.auto_login:
            self.login()
        client = self._get_client()
        try:
            result = client.query_history_k_data_plus(
                self._to_baostock_symbol(symbol),
                self.FIELDS,
                start_date=start_ts.strftime("%Y-%m-%d"),
                end_date=end_ts.strftime("%Y-%m-%d"),
                frequency="d",
                adjustflag=adjustflag,
            )
            code = str(getattr(result, "error_code", "0"))
            if code != "0":
                raise BaostockDailyBarQueryError(
                    f"baostock query failed: {getattr(result, 'error_msg', '')}"
                )
            raw = self._rows_to_frame(result)
        finally:
            if self.auto_login and self.auto_logout:
                self.logout()

        if raw.empty:
            return pd.DataFrame(columns=DAILY_BAR_COLUMNS)
        if "tradestatus" in raw.columns:
            raw = raw.loc[raw["tradestatus"].astype(str).str.strip() == "1"].copy()
        if raw.empty:
            return pd.DataFrame(columns=DAILY_BAR_COLUMNS)

        raw["symbol"] = DailyBarStore._normalize_symbol(symbol)
        raw["trade_date"] = pd.to_datetime(raw["date"], errors="coerce")
        raw["source"] = self.name
        raw["adjustflag"] = adjustflag
        return DailyBarStore.normalize_daily_bars(
            raw, adjustflag=adjustflag, source=self.name
        )

    # Compatibility aliases used in earlier development checkpoints.
    get_daily_bars = fetch_daily_bars
    fetch = fetch_daily_bars

    def close(self) -> None:
        self.logout()


# Alternate spelling used by the newer provider package.
BaoStockDailyBarProvider = BaostockDailyBarProvider
