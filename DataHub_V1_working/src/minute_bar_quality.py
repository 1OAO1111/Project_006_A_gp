from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.minute_bar_incremental import normalize_minute_bar_frame
from src.minute_bar_session import (
    TradeDayPredicate,
    expected_bar_ends,
    is_within_trading_session,
    next_bar_end,
)


@dataclass(frozen=True)
class MinuteBarQualityReport:
    row_count: int
    invalid_datetime_rows: int
    duplicate_rows: int
    out_of_session_rows: int
    non_monotonic_groups: int
    ohlc_violation_rows: int
    negative_volume_rows: int
    negative_amount_rows: int
    missing_bar_count: int
    missing_bars: pd.DatetimeIndex

    @property
    def passed(self) -> bool:
        return all(
            value == 0
            for value in (
                self.invalid_datetime_rows,
                self.duplicate_rows,
                self.out_of_session_rows,
                self.non_monotonic_groups,
                self.ohlc_violation_rows,
                self.negative_volume_rows,
                self.negative_amount_rows,
                self.missing_bar_count,
            )
        )


def _duplicate_keys(frame: pd.DataFrame) -> list[str]:
    keys = [
        column
        for column in ("symbol", "datetime", "source")
        if column in frame.columns
    ]
    if "datetime" not in keys:
        keys.append("datetime")
    return keys


def inspect_minute_bar_quality(
    frame: pd.DataFrame | None,
    *,
    frequency: str,
    start: object,
    end: object,
    is_trade_day: TradeDayPredicate | None = None,
) -> MinuteBarQualityReport:
    raw = pd.DataFrame() if frame is None else frame.copy()
    row_count = len(raw)

    if "datetime" not in raw.columns:
        invalid_datetime_rows = row_count
        valid = raw.iloc[0:0].copy()
        valid["datetime"] = pd.Series(dtype="datetime64[ns]")
    else:
        converted = pd.to_datetime(
            raw["datetime"],
            errors="coerce",
        )
        invalid_datetime_rows = int(converted.isna().sum())
        valid = raw.loc[converted.notna()].copy()
        valid["datetime"] = converted.loc[converted.notna()]

    duplicate_rows = int(
        valid.duplicated(
            subset=_duplicate_keys(valid),
            keep=False,
        ).sum()
    )

    out_of_session_rows = int(
        (~valid["datetime"].map(is_within_trading_session)).sum()
    )

    non_monotonic_groups = 0
    if not valid.empty:
        group_keys = [
            column
            for column in ("symbol", "source")
            if column in valid.columns
        ]
        if group_keys:
            for _, group in valid.groupby(
                group_keys,
                dropna=False,
                sort=False,
            ):
                if not group["datetime"].is_monotonic_increasing:
                    non_monotonic_groups += 1
        elif not valid["datetime"].is_monotonic_increasing:
            non_monotonic_groups = 1

    ohlc_violation_rows = 0
    required = {"open", "high", "low", "close"}
    if required.issubset(valid.columns):
        numeric = valid[list(required)].apply(
            pd.to_numeric,
            errors="coerce",
        )
        high_floor = numeric[["open", "low", "close"]].max(axis=1)
        low_ceiling = numeric[["open", "high", "close"]].min(axis=1)
        invalid_ohlc = (
            numeric["high"].lt(high_floor)
            | numeric["low"].gt(low_ceiling)
        )
        ohlc_violation_rows = int(invalid_ohlc.sum())

    negative_volume_rows = 0
    if "volume" in valid.columns:
        volume = pd.to_numeric(valid["volume"], errors="coerce")
        negative_volume_rows = int(volume.lt(0).sum())

    negative_amount_rows = 0
    if "amount" in valid.columns:
        amount = pd.to_numeric(valid["amount"], errors="coerce")
        negative_amount_rows = int(amount.lt(0).sum())

    expected = expected_bar_ends(
        start,
        end,
        frequency,
        is_trade_day=is_trade_day,
    )

    observed = pd.DatetimeIndex(
        valid.loc[
            valid["datetime"].map(is_within_trading_session),
            "datetime",
        ].drop_duplicates()
    )

    missing = expected.difference(observed)

    return MinuteBarQualityReport(
        row_count=row_count,
        invalid_datetime_rows=invalid_datetime_rows,
        duplicate_rows=duplicate_rows,
        out_of_session_rows=out_of_session_rows,
        non_monotonic_groups=non_monotonic_groups,
        ohlc_violation_rows=ohlc_violation_rows,
        negative_volume_rows=negative_volume_rows,
        negative_amount_rows=negative_amount_rows,
        missing_bar_count=len(missing),
        missing_bars=missing,
    )


def repair_minute_bar_frame(
    frame: pd.DataFrame | None,
) -> pd.DataFrame:
    """
    仅修复可确定的问题：
    - 删除无效 datetime；
    - 删除交易时段外数据；
    - 同主键保留最后一条；
    - 按 symbol/datetime/source 排序。

    缺失 K 线不会被插值，必须重新向 Provider 拉取。
    """
    normalized = normalize_minute_bar_frame(frame)
    if normalized.empty:
        return normalized

    keys = _duplicate_keys(normalized)

    result = normalized.drop_duplicates(
        subset=keys,
        keep="last",
    )

    sort_keys = [
        column
        for column in ("symbol", "datetime", "source")
        if column in result.columns
    ]

    return (
        result.sort_values(sort_keys, kind="stable")
        .reset_index(drop=True)
    )


def build_gap_fetch_ranges(
    missing_bars: pd.DatetimeIndex,
    frequency: str,
    *,
    is_trade_day: TradeDayPredicate | None = None,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """
    将缺失 K 线合并为最少的连续拉取区间。

    next_bar_end 会识别午间休市和跨交易日，因此：
    11:30 与 13:05 可被视为连续的相邻交易 K 线。
    """
    if missing_bars.empty:
        return []

    values = sorted(pd.Timestamp(value) for value in missing_bars)
    ranges: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    range_start = values[0]
    previous = values[0]

    for current in values[1:]:
        expected_next = next_bar_end(
            previous,
            frequency,
            is_trade_day=is_trade_day,
        )

        if current != expected_next:
            ranges.append((range_start, previous))
            range_start = current

        previous = current

    ranges.append((range_start, previous))
    return ranges
