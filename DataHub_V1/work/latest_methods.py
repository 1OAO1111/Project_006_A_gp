"""
DataHub_V1.1 latest update methods.

用法：
1. 打开 src/datahub.py
2. 找到 class DataHub:
3. 将本文件中的方法复制到 DataHub 类内部
4. 根据你项目现有缓存读取实现，确认 `_get_cached_bars_for_latest()` 是否需要调整

设计原则：
- 不重写已有增量/coverage/fetch_log 逻辑
- update_latest_bars() 只负责自动决定 start/end
- 真正拉取仍然交给已有 get_bars()
"""

from __future__ import annotations

from typing import Optional, Tuple

import pandas as pd

from src.frequency import (
    normalize_freq,
    next_fetch_start_after_coverage,
)


def _get_auto_latest_end(self, freq) -> pd.Timestamp:
    """
    根据频率自动生成 latest update 的 end。

    说明：
    - 1d / 1w / 1mo 使用今天日期 00:00:00
    - 分钟线使用当前时间
    - 交易日裁剪和非交易时间安全性继续交给 get_bars() 及已有逻辑处理
    """
    freq = normalize_freq(freq)
    now = pd.Timestamp.now()

    if freq in {"1d", "1w", "1mo"}:
        return now.normalize()

    return now


def _get_cached_bars_for_latest(self, symbol: str, freq) -> pd.DataFrame:
    """
    读取本地缓存中的 bars 数据，仅用于定位最后一根 datetime。

    这里是唯一可能需要你按项目实际情况调整的地方。

    目标：
    返回指定 symbol + freq 的本地缓存 DataFrame，至少包含 datetime 列。

    如果你的 DataHub 已经有类似方法，建议直接替换为：
        return self._read_cached_bars(symbol=symbol, freq=freq)
    或：
        return self._load_cached_bars(symbol, freq)

    当前实现做了几种常见兼容尝试：
    1. self._read_cached_bars(symbol, freq)
    2. self._load_cached_bars(symbol, freq)
    3. self._get_cached_bars(symbol, freq)
    4. self.storage.read_bars(symbol, freq)
    5. self.db.read_bars(symbol, freq)

    如果都不存在，则抛出 NotImplementedError。
    """
    freq = normalize_freq(freq)

    candidate_methods = [
        "_read_cached_bars",
        "_load_cached_bars",
        "_get_cached_bars",
    ]

    for method_name in candidate_methods:
        method = getattr(self, method_name, None)
        if callable(method):
            try:
                return method(symbol=symbol, freq=freq)
            except TypeError:
                return method(symbol, freq)

    storage = getattr(self, "storage", None)
    if storage is not None:
        read_bars = getattr(storage, "read_bars", None)
        if callable(read_bars):
            try:
                return read_bars(symbol=symbol, freq=freq)
            except TypeError:
                return read_bars(symbol, freq)

    db = getattr(self, "db", None)
    if db is not None:
        read_bars = getattr(db, "read_bars", None)
        if callable(read_bars):
            try:
                return read_bars(symbol=symbol, freq=freq)
            except TypeError:
                return read_bars(symbol, freq)

    raise NotImplementedError(
        "update_latest_bars() 需要读取本地缓存以定位最后一根 datetime。"
        "请在 DataHub 类中实现/对接 _get_cached_bars_for_latest(symbol, freq)。"
    )


def _get_latest_cached_datetime(self, symbol: str, freq) -> Optional[pd.Timestamp]:
    """
    返回本地缓存中指定 symbol + freq 的最后一根 datetime。

    如果没有缓存或缓存为空，返回 None。
    """
    df = self._get_cached_bars_for_latest(symbol, freq)

    if df is None or len(df) == 0:
        return None

    if "datetime" not in df.columns:
        raise ValueError("本地缓存 bars 数据必须包含 datetime 列。")

    dt = pd.to_datetime(df["datetime"], errors="coerce").dropna()

    if dt.empty:
        return None

    return pd.Timestamp(dt.max())


def _build_latest_update_range(
    self,
    symbol: str,
    freq,
    start=None,
) -> Tuple[pd.Timestamp, pd.Timestamp]:
    """
    构建 update_latest_bars() 使用的 start/end。

    规则：
    1. 本地有数据：
       start = latest_cached_datetime 之后的下一根起点
    2. 本地无数据：
       - start is None：抛 ValueError
       - start 不为空：从 start 初始化拉取
    3. end 自动取当前最新可用时间
    """
    freq = normalize_freq(freq)
    end_ts = self._get_auto_latest_end(freq)
    latest_dt = self._get_latest_cached_datetime(symbol, freq)

    if latest_dt is None:
        if start is None:
            raise ValueError(
                "首次执行 update_latest_bars() 时，本地没有缓存数据，必须提供 start。"
            )
        start_ts = pd.Timestamp(start)
    else:
        start_ts = next_fetch_start_after_coverage(
            coverage_end=latest_dt,
            request_end=end_ts,
            freq=freq,
        )

        if start_ts is None:
            # 已经覆盖到 end_ts 或超过 end_ts。
            # 返回一个空范围标记，调用方直接返回缓存。
            return end_ts, end_ts

    return pd.Timestamp(start_ts), pd.Timestamp(end_ts)


def update_latest_bars(
    self,
    symbol: str,
    freq,
    start=None,
    source: str = "auto",
    force_refresh_latest: bool = False,
):
    """
    自动补齐指定 symbol + freq 到当前最新可用 K 线。

    这是 DataHub_V1.1 的准实时更新入口。

    参数：
    - symbol: 股票代码，例如 "000001.SZ"
    - freq: 频率，例如 "5m" / "1d" / "1w" / "1mo"
    - start: 本地无缓存时的初始化起点
    - source: 数据源，默认 "auto"
    - force_refresh_latest:
        第一版保留参数。
        True 时对最新区间执行 force_refresh。
        具体刷新范围由 _build_latest_update_range() 得到。

    返回：
    - DataFrame，保持 get_bars() 原有返回格式

    设计：
    - 本函数不重新实现区间差集
    - 本函数只负责自动决定 start/end
    - 实际增量、缓存、fetch_log、duplicates 仍交给 get_bars()
    """
    freq = normalize_freq(freq)

    update_start, update_end = self._build_latest_update_range(
        symbol=symbol,
        freq=freq,
        start=start,
    )

    # 如果 update_start >= update_end，说明本地缓存已经覆盖到当前 end。
    # 此时不调用 get_bars()，避免制造无意义 fetch_log。
    if pd.Timestamp(update_start) >= pd.Timestamp(update_end):
        cached = self._get_cached_bars_for_latest(symbol, freq)
        if cached is None:
            return pd.DataFrame()
        if "datetime" in cached.columns:
            cached = cached.copy()
            cached["datetime"] = pd.to_datetime(cached["datetime"])
            cached = cached.sort_values("datetime").drop_duplicates("datetime")
        return cached

    return self.get_bars(
        symbol=symbol,
        freq=freq,
        start=update_start,
        end=update_end,
        source=source,
        force_refresh=force_refresh_latest,
    )
