# src/baostock_client.py

from __future__ import annotations

import atexit
from threading import RLock

import pandas as pd


class BaoStockClientError(Exception):
    """BaoStock 客户端异常。"""


class BaoStockClient:
    """
    BaoStock 共享客户端。

    特点：
    1. 延迟登录，第一次查询时才登录；
    2. 同一个客户端实例只登录一次；
    3. 交易日历和行情接口共用同一会话；
    4. Python 进程结束时自动登出；
    5. 查询过程加锁，避免并发访问全局 BaoStock 会话。
    """

    def __init__(self):
        self._lock = RLock()
        self._bs = None
        self._logged_in = False
        self._closed = False

        atexit.register(self.close)

    @property
    def is_logged_in(self) -> bool:
        return self._logged_in

    def _get_module(self):
        if self._bs is None:
            try:
                import baostock as bs
            except ImportError as exc:
                raise BaoStockClientError(
                    "未安装 baostock，请执行："
                    "pip install baostock"
                ) from exc

            self._bs = bs

        return self._bs

    def ensure_login(self):
        """
        确保 BaoStock 已登录。

        重复调用不会重复登录。
        """

        with self._lock:
            if self._logged_in:
                return

            bs = self._get_module()

            login_result = bs.login()

            if login_result.error_code != "0":
                raise BaoStockClientError(
                    "BaoStock 登录失败："
                    f"error_code={login_result.error_code}, "
                    f"error_msg={login_result.error_msg}"
                )

            self._logged_in = True
            self._closed = False

    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> pd.DataFrame:
        """
        查询历史 K 线并转换为 DataFrame。
        """

        with self._lock:
            self.ensure_login()

            result = self._bs.query_history_k_data_plus(
                code=code,
                fields=fields,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                adjustflag=adjustflag,
            )

            if result.error_code != "0":
                raise BaoStockClientError(
                    "BaoStock 行情查询失败："
                    f"error_code={result.error_code}, "
                    f"error_msg={result.error_msg}, "
                    f"code={code}, "
                    f"frequency={frequency}, "
                    f"start={start_date}, "
                    f"end={end_date}"
                )

            rows: list[list[str]] = []

            while result.next():
                rows.append(result.get_row_data())

            return pd.DataFrame(
                rows,
                columns=result.fields,
            )

    def query_trade_dates(
        self,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """
        查询交易日历并转换为 DataFrame。
        """

        with self._lock:
            self.ensure_login()

            result = self._bs.query_trade_dates(
                start_date=start_date,
                end_date=end_date,
            )

            if result.error_code != "0":
                raise BaoStockClientError(
                    "BaoStock 交易日历查询失败："
                    f"error_code={result.error_code}, "
                    f"error_msg={result.error_msg}, "
                    f"start={start_date}, "
                    f"end={end_date}"
                )

            rows: list[list[str]] = []

            while result.next():
                rows.append(result.get_row_data())

            return pd.DataFrame(
                rows,
                columns=result.fields,
            )

    def close(self):
        """
        关闭共享 BaoStock 会话。

        可重复调用。
        """

        with self._lock:
            if not self._logged_in:
                return

            try:
                self._bs.logout()
            finally:
                self._logged_in = False
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):
        self.close()
