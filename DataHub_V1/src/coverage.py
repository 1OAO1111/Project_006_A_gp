# src/coverage.py

from __future__ import annotations

from typing import Iterable

import pandas as pd

from src.frequency import (
    normalize_freq,
    get_freq_spec,
    next_fetch_start_after_coverage,
    previous_fetch_end_before_coverage,
)


Interval = tuple[pd.Timestamp, pd.Timestamp]


def _ts(value) -> pd.Timestamp:
    return pd.Timestamp(value)


def merge_intervals(
    intervals: Iterable[tuple],
    freq: str,
) -> list[Interval]:
    """
    合并覆盖区间。

    说明：
    - intervals 来自成功 fetch log 或 Manifest segments；
    - 使用 requested_start/requested_end 作为覆盖范围；
    - 相邻区间也应合并，例如：
      09:30-09:55 和 10:00-10:30 对 5m 来说是连续覆盖。
    """
    freq = normalize_freq(freq)
    spec = get_freq_spec(freq)

    cleaned: list[Interval] = []

    for start, end in intervals:
        if start is None or end is None:
            continue

        s = _ts(start)
        e = _ts(end)

        if s <= e:
            cleaned.append((s, e))

    if not cleaned:
        return []

    cleaned.sort(key=lambda x: x[0])

    merged: list[Interval] = []

    cur_start, cur_end = cleaned[0]

    for start, end in cleaned[1:]:
        # 判断两个区间是否连续或重叠
        if spec.group == "minute":
            max_gap_start = cur_end + spec.delta
        elif spec.group == "daily":
            max_gap_start = cur_end + pd.Timedelta(days=1)
        elif spec.group in {"weekly", "monthly"}:
            max_gap_start = cur_end + pd.Timedelta(days=1)
        else:
            max_gap_start = cur_end

        if start <= max_gap_start:
            cur_end = max(cur_end, end)
        else:
            merged.append((cur_start, cur_end))
            cur_start, cur_end = start, end

    merged.append((cur_start, cur_end))

    return merged


def subtract_covered_intervals(
    request_start,
    request_end,
    covered_intervals: Iterable[tuple],
    freq: str,
) -> list[Interval]:
    """
    从请求区间中减去已覆盖区间，得到真正缺失区间。

    例如：
    request: 09:30-11:00
    covered: 10:00-10:30
    missing:
      09:30-09:55
      10:35-11:00
    """
    freq = normalize_freq(freq)

    req_start = _ts(request_start)
    req_end = _ts(request_end)

    merged = merge_intervals(covered_intervals, freq=freq)

    if not merged:
        return [(req_start, req_end)]

    missing: list[Interval] = []
    cursor = req_start

    for cov_start, cov_end in merged:
        # 已覆盖区间完全在请求区间左侧
        if cov_end < cursor:
            continue

        # 已覆盖区间已经在请求区间右侧
        if cov_start > req_end:
            break

        # cursor 到 cov_start 前存在缺口
        if cov_start > cursor:
            gap_end = previous_fetch_end_before_coverage(
                freq=freq,
                coverage_start=cov_start,
            )

            if cursor <= gap_end:
                missing.append((cursor, gap_end))

        # cursor 移动到当前覆盖区间之后
        next_cursor = next_fetch_start_after_coverage(
            freq=freq,
            coverage_end=cov_end,
            request_end=req_end,
        )

        if next_cursor is None:
            cursor = req_end + pd.Timedelta(days=1)
        else:
            cursor = max(cursor, _ts(next_cursor))

        if cursor > req_end:
            break

    # 最后一个覆盖区间之后仍有右侧缺口
    if cursor <= req_end:
        missing.append((cursor, req_end))

    return missing


def is_fully_covered_by_intervals(
    request_start,
    request_end,
    covered_intervals: Iterable[tuple],
    freq: str,
) -> bool:
    """
    判断请求区间是否被覆盖区间集合完整覆盖。
    """
    missing = subtract_covered_intervals(
        request_start=request_start,
        request_end=request_end,
        covered_intervals=covered_intervals,
        freq=freq,
    )

    return len(missing) == 0
