# src/validation.py

from __future__ import annotations

import pandas as pd

from src.schemas import BAR_COLUMNS
from src.symbols import SymbolNormalizer


class DataValidationError(Exception):
    """数据校验异常。"""


class DataValidator:
    """
    K线数据校验器。

    标准字段：
    symbol, market, datetime, freq,
    open, high, low, close,
    volume, amount,
    source, adjust
    """

    PRICE_COLUMNS = ["open", "high", "low", "close"]

    def prepare_bars(
        self,
        df: pd.DataFrame,
        symbol: str,
        freq: str,
        source: str,
        adjust: str = "none",
    ) -> pd.DataFrame:
        """
        将适配器返回的 DataFrame 整理成标准结构。

        注意：
        这个函数不负责把中文列名改成英文列名；
        中文列名转换应该在 source adapter 内部完成。
        """

        if df is None or df.empty:
            raise DataValidationError("数据为空，无法标准化")

        symbol = SymbolNormalizer.to_internal(symbol)
        market = SymbolNormalizer.get_market(symbol)

        result = df.copy()

        result["symbol"] = symbol
        result["market"] = market
        result["freq"] = freq
        result["source"] = source
        result["adjust"] = adjust

        missing = set(BAR_COLUMNS) - set(result.columns)
        if missing:
            raise DataValidationError(f"标准化后仍缺少字段: {missing}")

        result = result[BAR_COLUMNS].copy()

        result["datetime"] = pd.to_datetime(result["datetime"])

        for col in self.PRICE_COLUMNS:
            result[col] = pd.to_numeric(result[col], errors="coerce").astype("float64")

        result["volume"] = pd.to_numeric(result["volume"], errors="coerce").fillna(0).astype("int64")
        result["amount"] = pd.to_numeric(result["amount"], errors="coerce").astype("float64")

        result["symbol"] = result["symbol"].astype("string")
        result["market"] = result["market"].astype("string")
        result["freq"] = result["freq"].astype("string")
        result["source"] = result["source"].astype("string")
        result["adjust"] = result["adjust"].astype("string")

        result = result.sort_values("datetime").reset_index(drop=True)

        return result

    def validate_bars(
        self,
        df: pd.DataFrame,
        symbol: str | None = None,
        freq: str | None = None,
        strict_session: bool = False,
    ) -> bool:
        """
        校验标准 K线 DataFrame。

        strict_session=True 时，会检查 A股交易时段。
        第一版建议默认 False，避免不同源分钟时间戳口径差异导致误杀。
        """

        if df is None or df.empty:
            raise DataValidationError("数据为空")

        missing = set(BAR_COLUMNS) - set(df.columns)
        if missing:
            raise DataValidationError(f"缺少字段: {missing}")

        if list(df.columns) != BAR_COLUMNS:
            raise DataValidationError(
                f"字段顺序不一致，期望: {BAR_COLUMNS}, 实际: {list(df.columns)}"
            )

        if symbol is not None:
            symbol = SymbolNormalizer.to_internal(symbol)
            if not (df["symbol"].astype(str) == symbol).all():
                raise DataValidationError(f"symbol 不一致，期望: {symbol}")

        if freq is not None:
            if not (df["freq"].astype(str) == freq).all():
                raise DataValidationError(f"freq 不一致，期望: {freq}")

        if df["datetime"].isna().any():
            raise DataValidationError("datetime 存在空值")

        if not df["datetime"].is_monotonic_increasing:
            raise DataValidationError("datetime 不是升序")

        if df["datetime"].duplicated().any():
            duplicated = df.loc[df["datetime"].duplicated(), "datetime"].head(5).tolist()
            raise DataValidationError(f"存在重复 datetime，例如: {duplicated}")

        for col in self.PRICE_COLUMNS:
            if df[col].isna().any():
                raise DataValidationError(f"{col} 存在 NaN")

            if (df[col] <= 0).any():
                raise DataValidationError(f"{col} 存在小于等于 0 的价格")

        if not (df["high"] >= df["low"]).all():
            raise DataValidationError("存在 high < low")

        if not (df["high"] >= df["open"]).all():
            raise DataValidationError("存在 high < open")

        if not (df["high"] >= df["close"]).all():
            raise DataValidationError("存在 high < close")

        if not (df["low"] <= df["open"]).all():
            raise DataValidationError("存在 low > open")

        if not (df["low"] <= df["close"]).all():
            raise DataValidationError("存在 low > close")

        if df["volume"].isna().any():
            raise DataValidationError("volume 存在 NaN")

        # amount 允许 NaN（部分数据源不提供成交额）。
        valid_amount = df["amount"].dropna()

        if (valid_amount < 0).any():
            raise DataValidationError("amount 存在负数")

        if strict_session:
            self.validate_a_share_session(df)

        return True

    def validate_a_share_session(self, df: pd.DataFrame) -> bool:
        """
        校验 A股交易时段。

        A股常规交易时段：
        09:30 - 11:30
        13:00 - 15:00

        注意：
        不同分钟线数据源的时间戳可能代表 bar 开始时间，也可能代表 bar 结束时间。
        因此这个函数建议在数据源口径确认后再开启。
        """

        datetimes = pd.to_datetime(df["datetime"])
        times = datetimes.dt.time

        morning_start = pd.to_datetime("09:30:00").time()
        morning_end = pd.to_datetime("11:30:00").time()
        afternoon_start = pd.to_datetime("13:00:00").time()
        afternoon_end = pd.to_datetime("15:00:00").time()

        morning = (times >= morning_start) & (times <= morning_end)
        afternoon = (times >= afternoon_start) & (times <= afternoon_end)

        invalid = ~(morning | afternoon)

        if invalid.any():
            examples = df.loc[invalid, "datetime"].head(5).tolist()
            raise DataValidationError(f"存在非交易时段数据，例如: {examples}")

        return True
