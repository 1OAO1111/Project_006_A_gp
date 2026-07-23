# src/trade_calendar.py

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from src.baostock_client import (
    BaoStockClient,
    BaoStockClientError,
)


class TradeCalendarError(Exception):
    pass


class TradeCalendar:
    """
    A股交易日历管理器。

    作用：
    1. 缓存交易日历到 DuckDB；
    2. 判断某天是否交易日；
    3. 找到某日期之后/之前的最近交易日；
    4. 将请求区间裁剪为真实交易日区间。
    """

    def __init__(
        self,
        db_path: str | Path = "data/duckdb/market.duckdb",
        client: BaoStockClient | None = None,
    ):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        self.client = client or BaoStockClient()
        self._init_table()

    def _connect(self):
        return duckdb.connect(str(self.db_path))

    def _init_table(self):
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS
                trade_calendar (
                    trade_date DATE PRIMARY KEY,
                    is_trading_day BOOLEAN,
                    source VARCHAR,
                    last_updated TIMESTAMP
                )
                """
            )

            con.execute(
                """
                CREATE TABLE IF NOT EXISTS
                trade_calendar_years (
                    calendar_year INTEGER
                        PRIMARY KEY,
                    source VARCHAR,
                    row_count INTEGER,
                    last_updated TIMESTAMP
                )
                """
            )

    @staticmethod
    def _normalize_date(value) -> pd.Timestamp:
        return pd.to_datetime(value).normalize()

    def ensure_range(
        self,
        start,
        end,
    ):
        """
        确保请求区间涉及的年份均已完整缓存。
        """

        start_ts = self._normalize_date(start)
        end_ts = self._normalize_date(end)

        if start_ts > end_ts:
            return

        for year in range(
            start_ts.year,
            end_ts.year + 1,
        ):
            self.ensure_year(year)

    def ensure_year(
        self,
        year: int,
        force_refresh: bool = False,
    ):
        """
        确保指定年份的完整交易日历已缓存。

        每个年份只请求一次 BaoStock。
        """

        year = int(year)

        if not force_refresh:
            if self.is_year_cached(year):
                return

        year_start = pd.Timestamp(
            year=year, month=1, day=1
        )
        year_end = pd.Timestamp(
            year=year, month=12, day=31
        )

        calendar_df = (
            self._fetch_baostock_calendar(
                year_start, year_end
            )
        )

        expected_dates = pd.date_range(
            year_start, year_end, freq="D"
        )

        actual_dates = (
            pd.to_datetime(
                calendar_df["trade_date"]
            )
            .drop_duplicates()
            .sort_values()
        )

        expected_count = len(expected_dates)
        actual_count = len(actual_dates)

        if actual_count != expected_count:
            raise TradeCalendarError(
                "交易日历年度数据不完整："
                f"year={year}, "
                f"expected={expected_count}, "
                f"actual={actual_count}"
            )

        actual_min = actual_dates.min().normalize()
        actual_max = actual_dates.max().normalize()

        if (
            actual_min != year_start
            or actual_max != year_end
        ):
            raise TradeCalendarError(
                "交易日历年度边界不完整："
                f"year={year}, "
                f"actual_min={actual_min}, "
                f"actual_max={actual_max}"
            )

        self._save_calendar_year(
            calendar_df, year
        )

    def is_year_cached(self, year: int) -> bool:
        """
        判断某一年是否已经完整缓存。
        """

        year = int(year)

        expected_count = len(
            pd.date_range(
                f"{year}-01-01",
                f"{year}-12-31",
                freq="D",
            )
        )

        with self._connect() as con:
            result = con.execute(
                """
                SELECT row_count
                FROM trade_calendar_years
                WHERE calendar_year = ?
                """,
                [year],
            ).fetchone()

        if result is None:
            return False

        return int(result[0]) == expected_count

    def _fetch_baostock_calendar(
        self,
        start_date,
        end_date,
    ) -> pd.DataFrame:
        """
        使用共享 BaoStock 会话获取交易日历。
        """

        start_text = pd.to_datetime(
            start_date
        ).strftime("%Y-%m-%d")

        end_text = pd.to_datetime(
            end_date
        ).strftime("%Y-%m-%d")

        try:
            raw_df = self.client.query_trade_dates(
                start_date=start_text,
                end_date=end_text,
            )

        except BaoStockClientError as exc:
            raise TradeCalendarError(
                str(exc)
            ) from exc

        if raw_df.empty:
            raise TradeCalendarError(
                "BaoStock 返回空交易日历："
                f"{start_text} ~ {end_text}"
            )

        required_columns = {
            "calendar_date",
            "is_trading_day",
        }

        missing = (
            required_columns
            - set(raw_df.columns)
        )

        if missing:
            raise TradeCalendarError(
                "BaoStock 交易日历字段不完整，"
                f"缺少：{missing}；"
                f"实际字段："
                f"{list(raw_df.columns)}"
            )

        result_df = pd.DataFrame({
            "trade_date": pd.to_datetime(
                raw_df["calendar_date"],
                errors="coerce",
            ).dt.date,
            "is_trading_day": (
                raw_df["is_trading_day"]
                .astype(str)
                .str.strip()
                .eq("1")
            ),
            "source": "baostock",
            "last_updated": pd.Timestamp.now(),
        })

        if result_df["trade_date"].isna().any():
            raise TradeCalendarError(
                "交易日历存在无法解析的日期"
            )

        return (
            result_df
            .drop_duplicates(
                subset=["trade_date"],
                keep="last",
            )
            .sort_values("trade_date")
            .reset_index(drop=True)
        )

    def _save_calendar_year(
        self,
        df: pd.DataFrame,
        year: int,
    ):
        """
        原子保存完整年度交易日历。
        """

        if df.empty:
            raise TradeCalendarError(
                f"{year} 年交易日历为空"
            )

        year = int(year)

        year_start = pd.Timestamp(
            year=year, month=1, day=1
        ).date()

        year_end = pd.Timestamp(
            year=year, month=12, day=31
        ).date()

        save_df = df.copy()

        save_df["trade_date"] = (
            pd.to_datetime(
                save_df["trade_date"]
            ).dt.date
        )

        save_df = save_df[
            (
                save_df["trade_date"]
                >= year_start
            )
            & (
                save_df["trade_date"]
                <= year_end
            )
        ].copy()

        row_count = len(save_df)

        with self._connect() as con:
            try:
                con.execute("BEGIN")

                con.execute(
                    """
                    DELETE FROM trade_calendar
                    WHERE trade_date
                        BETWEEN ? AND ?
                    """,
                    [year_start, year_end],
                )

                con.register(
                    "_calendar_year_df", save_df
                )

                con.execute(
                    """
                    INSERT INTO trade_calendar (
                        trade_date, is_trading_day,
                        source, last_updated
                    )
                    SELECT
                        trade_date, is_trading_day,
                        source, last_updated
                    FROM _calendar_year_df
                    """
                )

                con.execute(
                    """
                    DELETE FROM
                        trade_calendar_years
                    WHERE calendar_year = ?
                    """,
                    [year],
                )

                con.execute(
                    """
                    INSERT INTO
                        trade_calendar_years (
                            calendar_year,
                            source,
                            row_count,
                            last_updated
                        )
                    VALUES (?, ?, ?, ?)
                    """,
                    [
                        year,
                        "baostock",
                        row_count,
                        pd.Timestamp.now(),
                    ],
                )

                con.execute("COMMIT")

            except Exception:
                con.execute("ROLLBACK")
                raise

    def get_cached_years(self) -> pd.DataFrame:
        """
        查看已经缓存的交易日历年份。
        """

        with self._connect() as con:
            return con.execute(
                """
                SELECT
                    calendar_year,
                    source,
                    row_count,
                    last_updated
                FROM trade_calendar_years
                ORDER BY calendar_year
                """
            ).fetchdf()

    def get_trade_days(
        self,
        start,
        end,
    ) -> list[pd.Timestamp]:
        """
        获取区间内所有交易日。
        """

        start_ts = self._normalize_date(start)
        end_ts = self._normalize_date(end)

        if start_ts > end_ts:
            return []

        self.ensure_range(start_ts, end_ts)

        with self._connect() as con:
            df = con.execute(
                """
                SELECT trade_date
                FROM trade_calendar
                WHERE trade_date BETWEEN ? AND ?
                  AND is_trading_day = TRUE
                ORDER BY trade_date
                """,
                [
                    start_ts.date(),
                    end_ts.date(),
                ],
            ).fetchdf()

        if df.empty:
            return []

        return [
            pd.to_datetime(x).normalize()
            for x in df["trade_date"]
        ]

    def is_trade_day(self, date) -> bool:
        date_ts = self._normalize_date(date)
        self.ensure_range(date_ts, date_ts)

        with self._connect() as con:
            result = con.execute(
                """
                SELECT is_trading_day
                FROM trade_calendar
                WHERE trade_date = ?
                """,
                [date_ts.date()],
            ).fetchone()

        if result is None:
            return False

        return bool(result[0])

    def first_trade_day_on_or_after(
        self,
        date,
        upper_bound=None,
    ) -> pd.Timestamp | None:
        date_ts = self._normalize_date(date)

        if upper_bound is None:
            upper_ts = date_ts + pd.Timedelta(days=370)
        else:
            upper_ts = self._normalize_date(upper_bound)

        trade_days = self.get_trade_days(
            date_ts, upper_ts
        )

        if not trade_days:
            return None

        return trade_days[0]

    def last_trade_day_on_or_before(
        self,
        date,
        lower_bound=None,
    ) -> pd.Timestamp | None:
        date_ts = self._normalize_date(date)

        if lower_bound is None:
            lower_ts = date_ts - pd.Timedelta(days=370)
        else:
            lower_ts = self._normalize_date(lower_bound)

        trade_days = self.get_trade_days(
            lower_ts, date_ts
        )

        if not trade_days:
            return None

        return trade_days[-1]

    def next_trade_day_after(
        self,
        date,
        upper_bound=None,
    ) -> pd.Timestamp | None:
        date_ts = self._normalize_date(date)
        return self.first_trade_day_on_or_after(
            date_ts + pd.Timedelta(days=1),
            upper_bound=upper_bound,
        )

    def previous_trade_day_before(
        self,
        date,
        lower_bound=None,
    ) -> pd.Timestamp | None:
        date_ts = self._normalize_date(date)
        return self.last_trade_day_on_or_before(
            date_ts - pd.Timedelta(days=1),
            lower_bound=lower_bound,
        )

    def clip_to_trade_range(
        self,
        start,
        end,
    ) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        start_ts = self._normalize_date(start)
        end_ts = self._normalize_date(end)

        if start_ts > end_ts:
            return None

        first_trade_day = self.first_trade_day_on_or_after(
            start_ts, upper_bound=end_ts
        )
        last_trade_day = self.last_trade_day_on_or_before(
            end_ts, lower_bound=start_ts
        )

        if first_trade_day is None or last_trade_day is None:
            return None

        if first_trade_day > last_trade_day:
            return None

        return first_trade_day, last_trade_day
