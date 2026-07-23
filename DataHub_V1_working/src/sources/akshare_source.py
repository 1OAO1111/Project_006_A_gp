# src/sources/akshare_source.py

from __future__ import annotations

import pandas as pd

from src.sources.base import (
    BaseSource,
    EmptyDataError,
    SourceDataQualityError,
)
from src.symbols import SymbolNormalizer
from src.validation import DataValidator


class AKShareSource(BaseSource):
    """AKShare 数据源适配器。"""

    name = "akshare"

    MINUTE_FREQ_MAP = {
        "1m": "1",
        "5m": "5",
        "15m": "15",
        "30m": "30",
        "60m": "60",
    }

    PERIOD_FREQ_MAP = {
        "1d": "daily",
        "1w": "weekly",
        "1mo": "monthly",
    }

    COLUMN_MAP = {
        "时间": "datetime",
        "日期": "datetime",
        "开盘": "open",
        "最高": "high",
        "最低": "low",
        "收盘": "close",
        "成交量": "volume",
        "成交额": "amount",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.validator = DataValidator()

    def _fetch_bars_impl(
        self,
        symbol: str,
        freq: str,
        start,
        end,
        adjust: str,
    ) -> pd.DataFrame:
        import akshare as ak

        internal_symbol = SymbolNormalizer.to_internal(symbol)
        ak_symbol = SymbolNormalizer.to_akshare(internal_symbol)

        freq = self.normalize_freq(freq)
        adjust = self.normalize_adjust(adjust)

        start_ts = pd.to_datetime(start)
        end_ts = pd.to_datetime(end)

        if start_ts > end_ts:
            raise ValueError(f"start 不能大于 end：{start} > {end}")

        if freq in self.MINUTE_FREQ_MAP:
            raw_df = self._fetch_minute_bars(
                ak=ak,
                symbol=ak_symbol,
                freq=freq,
                start=start_ts,
                end=end_ts,
                adjust=adjust,
            )
            actual_source = "akshare_em"

        elif freq in self.PERIOD_FREQ_MAP:
            raw_df, actual_source = self._fetch_period_bars(
                ak=ak,
                symbol=ak_symbol,
                freq=freq,
                start=start_ts,
                end=end_ts,
                adjust=adjust,
            )
        else:
            raise ValueError(f"AKShare 暂不支持周期：{freq}")

        if raw_df is None or raw_df.empty:
            raise EmptyDataError(
                f"AKShare 返回空数据："
                f"{internal_symbol}, {freq}, {start} ~ {end}"
            )

        standard_df = self._convert_columns(raw_df)

        standard_df = self.validator.prepare_bars(
            df=standard_df,
            symbol=internal_symbol,
            freq=freq,
            source=actual_source,
            adjust=adjust,
        )

        # 再次按实际请求区间过滤，避免接口返回超出区间的数据。
        standard_df = standard_df[
            (standard_df["datetime"] >= start_ts)
            & (standard_df["datetime"] <= end_ts)
        ].copy()

        standard_df = (
            standard_df
            .sort_values("datetime")
            .drop_duplicates(subset=["datetime"], keep="last")
            .reset_index(drop=True)
        )

        if standard_df.empty:
            raise EmptyDataError(
                f"AKShare 返回数据不在请求区间内："
                f"{internal_symbol}, {freq}, {start} ~ {end}"
            )

        self._check_akshare_specific_quality(
            df=standard_df,
            freq=freq,
        )

        return standard_df

    def _fetch_minute_bars(
        self,
        ak,
        symbol: str,
        freq: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        adjust: str,
    ) -> pd.DataFrame:
        period = self.MINUTE_FREQ_MAP[freq]

        if freq == "1m" and adjust != "none":
            raise ValueError(
                "AKShare 的 1m 数据不支持前复权或后复权，"
                "请将 adjust 设置为 none"
            )

        ak_adjust = self.to_akshare_adjust(adjust)

        return ak.stock_zh_a_hist_min_em(
            symbol=symbol,
            start_date=start.strftime("%Y-%m-%d %H:%M:%S"),
            end_date=end.strftime("%Y-%m-%d %H:%M:%S"),
            period=period,
            adjust=ak_adjust,
        )

    def _fetch_period_bars(
        self,
        ak,
        symbol: str,
        freq: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        adjust: str,
    ) -> tuple[pd.DataFrame, str]:
        """
        日、周、月数据获取。

        首选东方财富；
        东方财富日线失败时，自动降级到腾讯日线。

        返回 (DataFrame, source_tag)。
        """

        period = self.PERIOD_FREQ_MAP[freq]
        ak_adjust = self.to_akshare_adjust(adjust)

        try:
            em_df = ak.stock_zh_a_hist(
                symbol=symbol,
                period=period,
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                adjust=ak_adjust,
            )
            return em_df, "akshare_em"

        except Exception as eastmoney_error:
            # 腾讯备用接口目前只处理日线。
            if freq != "1d":
                raise eastmoney_error

            internal_symbol = SymbolNormalizer.to_internal(symbol)
            code = SymbolNormalizer.get_code(internal_symbol)
            market = SymbolNormalizer.get_market(internal_symbol)

            # 当前先支持沪深股票。
            if market not in {"SZ", "SH"}:
                raise RuntimeError(
                    f"东方财富接口失败，腾讯备用接口暂不处理 {market} 市场："
                    f"{eastmoney_error}"
                ) from eastmoney_error

            tx_symbol = f"{market.lower()}{code}"

            try:
                tx_df = ak.stock_zh_a_hist_tx(
                    symbol=tx_symbol,
                    start_date=start.strftime("%Y%m%d"),
                    end_date=end.strftime("%Y%m%d"),
                    adjust=ak_adjust,
                    timeout=15,
                )

            except Exception as tencent_error:
                raise RuntimeError(
                    "AKShare 东方财富和腾讯日线接口均失败；"
                    f"东方财富错误：{eastmoney_error}；"
                    f"腾讯错误：{tencent_error}"
                ) from tencent_error

            if tx_df is None or tx_df.empty:
                return tx_df, "akshare_tx"

            # 转换为 _convert_columns() 能识别的中文字段。
            tx_df = tx_df.rename(
                columns={
                    "date": "日期",
                    "open": "开盘",
                    "close": "收盘",
                    "high": "最高",
                    "low": "最低",
                    # 腾讯 amount 表示成交量，单位为手。
                    "amount": "成交量",
                }
            )

            # 腾讯日线接口没有提供货币成交额，标记为 NaN。
            tx_df["成交额"] = float("nan")

            return tx_df, "akshare_tx"

    def _convert_columns(self, raw_df: pd.DataFrame) -> pd.DataFrame:
        """
        将 AKShare 中文字段转换成 DataHub 标准字段。
        """

        df = raw_df.copy()
        df = df.rename(columns=self.COLUMN_MAP)

        required = [
            "datetime",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ]

        missing = set(required) - set(df.columns)
        if missing:
            raise SourceDataQualityError(
                f"AKShare 返回字段不完整，缺少：{missing}；"
                f"实际字段：{list(raw_df.columns)}"
            )

        # 某些接口可能没有成交额。
        if "amount" not in df.columns:
            df["amount"] = float("nan")

        # AKShare 东方财富、腾讯接口的成交量按"手"返回，
        # DataHub 统一转换为"股"。
        df["volume"] = (
            pd.to_numeric(
                df["volume"],
                errors="coerce",
            ) * 100
        )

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

    def _check_akshare_specific_quality(
        self,
        df: pd.DataFrame,
        freq: str,
    ):
        """
        AKShare 特定数据质量检查。

        不对无效开盘价进行静默填充，防止策略使用伪造 OHLC。
        """

        if freq == "1m":
            invalid_open = df["open"] <= 0

            if invalid_open.any():
                examples = (
                    df.loc[invalid_open, ["datetime", "open", "close"]]
                    .head(5)
                    .to_dict("records")
                )

                raise SourceDataQualityError(
                    "AKShare 1m 数据中存在开盘价为 0 的记录。"
                    "这是该接口已知的数据口径限制，当前版本拒绝将其写入 "
                    f"processed 层。示例：{examples}"
                )

    @classmethod
    def normalize_freq(cls, freq: str) -> str:
        if not freq:
            raise ValueError("freq 不能为空")

        value = str(freq).strip().lower()

        aliases = {
            "1": "1m",
            "min": "1m",
            "minute": "1m",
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
    def normalize_adjust(adjust: str) -> str:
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
                f"未知复权方式：{adjust}，"
                "可选值为 none、qfq、hfq"
            )

        return aliases[value]

    @staticmethod
    def to_akshare_adjust(adjust: str) -> str:
        mapping = {
            "none": "",
            "qfq": "qfq",
            "hfq": "hfq",
        }

        return mapping[adjust]

