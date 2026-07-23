from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from src.minute_bar_incremental import MinuteBarCacheKey, merge_minute_bars
from src.minute_bar_quality import (
    MinuteBarQualityReport,
    build_gap_fetch_ranges,
    inspect_minute_bar_quality,
    repair_minute_bar_frame,
)
from src.minute_bar_session import TradeDayPredicate
from src.minute_bar_storage import MinuteBarParquetStore


FetchRemote = Callable[..., pd.DataFrame]


@dataclass(frozen=True)
class MinuteBarRepairResult:
    key: MinuteBarCacheKey
    before: MinuteBarQualityReport
    after: MinuteBarQualityReport
    fetched_ranges: tuple[tuple[pd.Timestamp, pd.Timestamp], ...]
    fetched_rows: int
    written: bool
    data: pd.DataFrame


def repair_minute_bar_partition(
    *,
    store: MinuteBarParquetStore,
    key: MinuteBarCacheKey,
    start: object,
    end: object,
    fetch_remote: FetchRemote,
    is_trade_day: TradeDayPredicate | None = None,
) -> MinuteBarRepairResult:
    """
    修复单个分钟线缓存分区。

    流程：
    1. 读取原始 Parquet；
    2. 检测重复、非法时间、时段外数据和缺口；
    3. 清洗确定性错误；
    4. 对缺口按连续区间重新拉取；
    5. 合并后整体原子替换；
    6. 再次执行质量检查。
    """
    raw = store.read_raw(key)

    before = inspect_minute_bar_quality(
        raw,
        frequency=key.frequency,
        start=start,
        end=end,
        is_trade_day=is_trade_day,
    )

    repaired = repair_minute_bar_frame(raw)

    ranges = build_gap_fetch_ranges(
        before.missing_bars,
        key.frequency,
        is_trade_day=is_trade_day,
    )

    fetched_frames: list[pd.DataFrame] = []
    fetched_rows = 0

    for fetch_start, fetch_end in ranges:
        frame = fetch_remote(
            symbol=key.symbol,
            frequency=key.frequency,
            start=fetch_start,
            end=fetch_end,
            source=key.source,
            adjust=(
                None
                if key.adjust == "none"
                else key.adjust
            ),
        )

        if frame is not None and not frame.empty:
            fetched_frames.append(frame)
            fetched_rows += len(frame)

    merged = repaired

    for frame in fetched_frames:
        merged = merge_minute_bars(
            merged,
            frame,
        )

    changed = not raw.reset_index(drop=True).equals(
        merged.reset_index(drop=True)
    )

    if changed:
        store.replace(key, merged)

    final_data = store.read(key, start, end) if changed else merged

    after = inspect_minute_bar_quality(
        final_data,
        frequency=key.frequency,
        start=start,
        end=end,
        is_trade_day=is_trade_day,
    )

    return MinuteBarRepairResult(
        key=key,
        before=before,
        after=after,
        fetched_ranges=tuple(ranges),
        fetched_rows=fetched_rows,
        written=changed,
        data=final_data,
    )
