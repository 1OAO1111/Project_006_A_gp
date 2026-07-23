from __future__ import annotations

from typing import Iterable

import pandas as pd


def _iter_exception_messages(exc: BaseException) -> Iterable[str]:
    current: BaseException | None = exc
    seen: set[int] = set()

    while current is not None and id(current) not in seen:
        seen.add(id(current))

        yield current.__class__.__name__
        yield str(current)

        next_exc = current.__cause__ or current.__context__
        current = next_exc


def is_transient_online_error(exc: Exception) -> bool:
    text = " ".join(_iter_exception_messages(exc)).lower()

    keywords = [
        "connection aborted",
        "connection error",
        "connection reset",
        "connection refused",
        "remote disconnected",
        "remotedisconnected",
        "remote end closed connection without response",
        "protocolerror",
        "read timed out",
        "max retries exceeded",
        "temporarily unavailable",
        "login failed",
        "login error",
        "network",
        "timeout",
        "timed out",
        "远程主机",
        "连接",
        "超时",
        "接收数据异常",
    ]

    return any(keyword in text for keyword in keywords)


def print_and_validate_provider_router_result(
    df: pd.DataFrame,
    *,
    expected_source: str,
    smoke_name: str,
) -> None:
    print(f"rows: {len(df)}")
    print(f"columns: {list(df.columns)}")

    if df.empty:
        raise AssertionError(f"{smoke_name} returned empty DataFrame.")

    if "source" not in df.columns:
        raise AssertionError(f"{smoke_name} result missing source column.")

    sources = set(df["source"].dropna().astype(str))
    source_text = ", ".join(sorted(sources))
    print(f"source: {source_text}")

    if sources != {expected_source}:
        raise AssertionError(f"Unexpected source values: {sources}")
