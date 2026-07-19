# src/frequency.py

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd

FreqGroup = Literal["minute", "daily", "weekly", "monthly"]


@dataclass(frozen=True)
class FrequencySpec:
    freq: str
    group: FreqGroup
    delta: pd.Timedelta | None = None


_FREQ_SPECS: dict[str, FrequencySpec] = {
    "1m": FrequencySpec(freq="1m", group="minute", delta=pd.Timedelta(minutes=1)),
    "5m": FrequencySpec(freq="5m", group="minute", delta=pd.Timedelta(minutes=5)),
    "15m": FrequencySpec(freq="15m", group="minute", delta=pd.Timedelta(minutes=15)),
    "30m": FrequencySpec(freq="30m", group="minute", delta=pd.Timedelta(minutes=30)),
    "60m": FrequencySpec(freq="60m", group="minute", delta=pd.Timedelta(minutes=60)),
    "1d": FrequencySpec(freq="1d", group="daily", delta=pd.Timedelta(days=1)),
    "1w": FrequencySpec(freq="1w", group="weekly", delta=None),
    "1mo": FrequencySpec(freq="1mo", group="monthly", delta=None),
}


def normalize_freq(freq: str) -> str:
    """
    统一频率字符串。
    """
    if freq is None:
        raise ValueError("freq cannot be None")

    f = str(freq).strip().lower()

    alias = {
        "d": "1d",
        "day": "1d",
        "daily": "1d",
        "1day": "1d",
        "w": "1w",
        "week": "1w",
        "weekly": "1w",
        "1week": "1w",
        "m": "1mo",
        "mo": "1mo",
        "month": "1mo",
        "monthly": "1mo",
        "1month": "1mo",
        "min": "1m",
        "1min": "1m",
        "5min": "5m",
        "15min": "15m",
        "30min": "30m",
        "60min": "60m",
    }

    f = alias.get(f, f)

    if f not in _FREQ_SPECS:
        raise ValueError(
            f"Unsupported freq: {freq}. "
            f"Supported: {sorted(_FREQ_SPECS.keys())}"
        )

    return f


def get_freq_spec(freq: str) -> FrequencySpec:
    return _FREQ_SPECS[normalize_freq(freq)]


def is_minute_freq(freq: str) -> bool:
    return get_freq_spec(freq).group == "minute"


def is_daily_freq(freq: str) -> bool:
    return get_freq_spec(freq).group == "daily"


def is_weekly_freq(freq: str) -> bool:
    return get_freq_spec(freq).group == "weekly"


def is_monthly_freq(freq: str) -> bool:
    return get_freq_spec(freq).group == "monthly"


def is_date_based_freq(freq: str) -> bool:
    return get_freq_spec(freq).group in {"daily", "weekly", "monthly"}


def to_timestamp(value) -> pd.Timestamp:
    if value is None:
        raise ValueError("timestamp value cannot be None")
    return pd.Timestamp(value)


def next_minute_fetch_start(freq: str, coverage_end) -> pd.Timestamp:
    """
    分钟线增量起点。

    原则：
    - coverage_end 是本地已有的最后一根 K 线 datetime；
    - 下一次拉取从 coverage_end + freq_delta 开始；
    - 避免重复拉最后一根已有分钟 K 线。
    """
    spec = get_freq_spec(freq)

    if spec.group != "minute":
        raise ValueError(
            f"next_minute_fetch_start only supports minute freq, got {freq}"
        )

    if coverage_end is None:
        raise ValueError("coverage_end cannot be None")

    return to_timestamp(coverage_end) + spec.delta


def next_week_fetch_start(coverage_end) -> pd.Timestamp:
    """
    周线增量起点。

    约定：
    - 周线 datetime 视为该周聚合 K 线对应的日期；
    - 已有 coverage_end 后，下一次从下一周周一开始请求；
    - 这样可以避免重复请求上一周。
    """
    dt = to_timestamp(coverage_end).normalize()
    days_to_next_monday = 7 - dt.weekday()

    if days_to_next_monday <= 0:
        days_to_next_monday = 7

    return dt + pd.Timedelta(days=days_to_next_monday)


def next_month_fetch_start(coverage_end) -> pd.Timestamp:
    """
    月线增量起点。

    约定：
    - 月线 datetime 视为该月聚合 K 线对应的日期；
    - 已有 coverage_end 后，下一次从下个月 1 日开始请求。
    """
    dt = to_timestamp(coverage_end).normalize()
    next_month = dt + pd.offsets.MonthBegin(1)
    return pd.Timestamp(next_month)


def previous_fetch_end_before_coverage(freq: str, coverage_start) -> pd.Timestamp:
    """
    根据已有覆盖起点，计算左侧缺口的结束时间。

    规则：
    - 分钟线：coverage_start - freq_delta
    - 日线、周线、月线：coverage_start 前一天
    """
    spec = get_freq_spec(freq)

    if coverage_start is None:
        raise ValueError("coverage_start cannot be None")

    coverage_start_ts = to_timestamp(coverage_start)

    if spec.group == "minute":
        return coverage_start_ts - spec.delta

    if spec.group in {"daily", "weekly", "monthly"}:
        return coverage_start_ts.normalize() - pd.Timedelta(days=1)

    raise ValueError(f"Unsupported freq group: {spec.group}")


def next_fetch_start_after_coverage(
    freq: str,
    coverage_end,
    trade_calendar=None,
    request_end=None,
) -> pd.Timestamp | None:
    """
    根据已有覆盖终点，计算下一次增量拉取起点。
    """
    spec = get_freq_spec(freq)

    if coverage_end is None:
        return None

    coverage_end_ts = to_timestamp(coverage_end)

    if spec.group == "minute":
        return next_minute_fetch_start(freq, coverage_end)

    if spec.group == "daily":
        next_start = coverage_end_ts.normalize() + pd.Timedelta(days=1)
        if request_end is not None and next_start > pd.Timestamp(request_end):
            return None
        return next_start

    if spec.group == "weekly":
        return next_week_fetch_start(coverage_end)

    if spec.group == "monthly":
        return next_month_fetch_start(coverage_end)

    raise ValueError(f"Unsupported freq group: {spec.group}")


def should_fetch_range(start, end) -> bool:
    """
    判断计算出的拉取区间是否有效。
    """
    if start is None or end is None:
        return False

    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)

    return start_ts <= end_ts


def build_simple_incremental_range(
    freq: str,
    request_start,
    request_end,
    coverage_start=None,
    coverage_end=None,
    force_refresh: bool = False,
    trade_calendar=None,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """
    构建单缺口增量拉取区间。

    适合先替换当前最常见场景：
    - 本地完全没有数据；
    - 本地已有连续覆盖；
    - 只需要向右侧补新数据；
    - force_refresh=True 时整段重拉。
    """
    freq = normalize_freq(freq)

    req_start = pd.Timestamp(request_start)
    req_end = pd.Timestamp(request_end)

    if force_refresh:
        return [(req_start, req_end)]

    if coverage_start is None or coverage_end is None:
        return [(req_start, req_end)]

    cov_start = pd.Timestamp(coverage_start)
    cov_end = pd.Timestamp(coverage_end)

    # 已有覆盖完全包含请求区间
    if cov_start <= req_start and cov_end >= req_end:
        return []

    ranges: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    # 左侧缺口：请求开始早于已有覆盖开始
    if req_start < cov_start:
        left_start = req_start
        left_end = previous_fetch_end_before_coverage(
            freq=freq,
            coverage_start=cov_start,
        )

        if should_fetch_range(left_start, left_end):
            ranges.append((pd.Timestamp(left_start), pd.Timestamp(left_end)))

    # 右侧缺口
    if req_end > cov_end:
        right_start = next_fetch_start_after_coverage(
            freq=freq,
            coverage_end=cov_end,
            trade_calendar=trade_calendar,
            request_end=req_end,
        )

        if should_fetch_range(right_start, req_end):
            ranges.append((pd.Timestamp(right_start), req_end))

    return ranges
