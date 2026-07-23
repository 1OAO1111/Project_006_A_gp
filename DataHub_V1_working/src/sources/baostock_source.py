# src/sources/baostock_source.py

from __future__ import annotations

import pandas as pd

from src.baostock_client import (
    BaoStockClient,
    BaoStockClientError,
)
from src.sources.base import (
    BaseSource,
    EmptyDataError,
    SourceDataQualityError,
    SourceError,
)
from src.symbols import SymbolNormalizer
from src.validation import DataValidator


class BaoStockSource(BaseSource):
    """
    BaoStock K线数据适配器。

    支持周期：
    5m、15m、30m、60m
    1d、1w、1mo

    DataHub 标准单位：
    volume：股
    amount：人民币元
    """

    name = "baostock"

    FREQ_MAP = {
        "5m": "5",
        "15m": "15",
        "30m": "30",
        "60m": "60",
        "1d": "d",
        "1w": "w",
        "1mo": "m",
    }

    ADJUST_MAP = {
        "none": "3",
        "qfq": "2",
        "hfq": "1",
    }

    DAILY_FIELDS = (
        "date,code,open,high,low,close,"
        "volume,amount,adjustflag,tradestatus"
    )

    PERIOD_FIELDS = (
        "date,code,open,high,low,close,"
        "volume,amount,adjustflag"
    )

    MINUTE_FIELDS = (
        "date,time,code,open,high,low,close,"
        "volume,amount,adjustflag"
    )

    def __init__(
        self,
        *args,
        client: BaoStockClient | None = None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.validator = DataValidator()
        self.client = client or BaoStockClient()

    def _fetch_bars_impl(
        self,
        symbol: str,
        freq: str,
        start,
        end,
        adjust: str,
    ) -> pd.DataFrame:
        internal_symbol = (
            SymbolNormalizer.to_internal(symbol)
        )

        baostock_symbol = (
            SymbolNormalizer.to_baostock(
                internal_symbol
            )
        )

        freq = self.normalize_freq(freq)
        adjust = self.normalize_adjust(adjust)

        if freq not in self.FREQ_MAP:
            raise ValueError(
                f"BaoStock 不支持周期：{freq}"
            )

        start_ts = pd.to_datetime(start)
        end_ts = pd.to_datetime(end)

        if start_ts > end_ts:
            raise ValueError(
                f"start 不能大于 end："
                f"{start_ts} > {end_ts}"
            )

        bs_frequency = self.FREQ_MAP[freq]
        bs_adjust = self.ADJUST_MAP[adjust]
        fields = self.get_fields(freq)

        try:
            raw_df = (
                self.client.query_history_k_data_plus(
                    code=baostock_symbol,
                    fields=fields,
                    start_date=(
                        start_ts.strftime("%Y-%m-%d")
                    ),
                    end_date=(
                        end_ts.strftime("%Y-%m-%d")
                    ),
                    frequency=bs_frequency,
                    adjustflag=bs_adjust,
                )
            )

        except BaoStockClientError as exc:
            raise SourceError(str(exc)) from exc

        if raw_df.empty:
            raise EmptyDataError(
                "BaoStock 返回空数据："
                f"{internal_symbol}, {freq}, "
                f"{start_ts} ~ {end_ts}"
            )

        standard_df = self._convert_columns(
            raw_df=raw_df,
            freq=freq,
        )

        standard_df = self.validator.prepare_bars(
            df=standard_df,
            symbol=internal_symbol,
            freq=freq,
            source=self.name,
            adjust=adjust,
        )

        standard_df = standard_df[
            (
                standard_df["datetime"]
                >= start_ts
            )
            & (
                standard_df["datetime"]
                <= end_ts
            )
        ].copy()

        standard_df = (
            standard_df
            .sort_values("datetime")
            .drop_duplicates(
                subset=["datetime"],
                keep="last",
            )
            .reset_index(drop=True)
        )

        if standard_df.empty:
            raise EmptyDataError(
                "BaoStock 返回的数据不在请求区间内："
                f"{internal_symbol}, {freq}, "
                f"{start_ts} ~ {end_ts}"
            )

        return standard_df

    def _convert_columns(
        self,
        raw_df: pd.DataFrame,
        freq: str,
    ) -> pd.DataFrame:
        """
        将 BaoStock 字段转换为 DataHub 标准字段。
        """

        df = raw_df.copy()

        # 日线可能包含停牌记录。
        if "tradestatus" in df.columns:
            df = df[
                df["tradestatus"].astype(str).str.strip() == "1"
            ].copy()

        if df.empty:
            raise EmptyDataError(
                "BaoStock 返回的数据全部为非交易状态"
            )

        if freq in {"5m", "15m", "30m", "60m"}:
            if "time" not in df.columns:
                raise SourceDataQualityError(
                    "BaoStock 分钟数据缺少 time 字段"
                )

            df["datetime"] = self._parse_minute_datetime(df)

        else:
            if "date" not in df.columns:
                raise SourceDataQualityError(
                    "BaoStock 周期数据缺少 date 字段"
                )

            df["datetime"] = pd.to_datetime(
                df["date"],
                errors="coerce",
            )

        rename_map = {
            "open": "open",
            "high": "high",
            "low": "low",
            "close": "close",
            "volume": "volume",
            "amount": "amount",
        }

        df = df.rename(columns=rename_map)

        required = [
            "datetime",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
        ]

        missing = set(required) - set(df.columns)

        if missing:
            raise SourceDataQualityError(
                f"BaoStock 返回字段不完整，缺少：{missing}；"
                f"实际字段：{list(raw_df.columns)}"
            )

        if df["datetime"].isna().any():
            examples = raw_df.loc[
                df["datetime"].isna()
            ].head(5).to_dict("records")

            raise SourceDataQualityError(
                "BaoStock 时间字段解析失败，"
                f"示例：{examples}"
            )

        # BaoStock volume 已经是"股"，无需乘除 100。
        return df[
            [
                "datetime",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
            ]
        ].copy()

    @staticmethod
    def _parse_minute_datetime(
        df: pd.DataFrame,
    ) -> pd.Series:
        """
        解析 BaoStock 分钟时间。

        常见格式：
        20240102100500000

        取前14位：
        YYYYMMDDHHMMSS
        """

        time_digits = (
            df["time"]
            .astype(str)
            .str.replace(r"\D", "", regex=True)
        )

        date_digits = (
            df["date"]
            .astype(str)
            .str.replace(r"\D", "", regex=True)
        )

        full_datetime = time_digits.str.slice(0, 14)

        # 兼容 time 只返回 HHMMSS 的情况。
        short_mask = time_digits.str.len() < 14

        if short_mask.any():
            short_time = (
                time_digits.loc[short_mask]
                .str.zfill(6)
                .str.slice(0, 6)
            )

            full_datetime.loc[short_mask] = (
                date_digits.loc[short_mask] + short_time
            )

        return pd.to_datetime(
            full_datetime,
            format="%Y%m%d%H%M%S",
            errors="coerce",
        )

    @classmethod
    def get_fields(cls, freq: str) -> str:
        if freq == "1d":
            return cls.DAILY_FIELDS

        if freq in {"1w", "1mo"}:
            return cls.PERIOD_FIELDS

        if freq in {"5m", "15m", "30m", "60m"}:
            return cls.MINUTE_FIELDS

        raise ValueError(f"BaoStock 不支持周期：{freq}")

    @staticmethod
    def normalize_freq(freq: str) -> str:
        if not freq:
            raise ValueError("freq 不能为空")

        value = str(freq).strip().lower()

        aliases = {
            "5": "5m",
            "15": "15m",
            "30": "30m",
            "60": "60m",
            "d": "1d",
            "day": "1d",
            "daily": "1d",
            "w": "1w",
            "week": "1w",
            "weekly": "1w",
            "m": "1mo",
            "month": "1mo",
            "monthly": "1mo",
        }

        return aliases.get(value, value)

    @staticmethod
    def normalize_adjust(adjust: str | None) -> str:
        if adjust is None:
            return "none"

        value = str(adjust).strip().lower()

        aliases = {
            "": "none",
            "none": "none",
            "raw": "none",
            "不复权": "none",
            "qfq": "qfq",
            "前复权": "qfq",
            "hfq": "hfq",
            "后复权": "hfq",
        }

        if value not in aliases:
            raise ValueError(
                f"未知复权方式：{adjust}；"
                "可选 none、qfq、hfq"
            )

        return aliases[value]
