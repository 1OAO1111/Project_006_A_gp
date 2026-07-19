from datetime import date

import pandas as pd

from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
    make_backfill_job_id,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def test_plan_splits_by_symbol_and_trade_day():
    tasks = build_minute_bar_backfill_plan(
        symbols=["000001.sz", "600000.SH"],
        frequency="5m",
        start="2026-07-17 14:55:00",
        end="2026-07-20 09:40:00",
        source="akshare",
        adjust=None,
        is_trade_day=weekday,
    )
    assert len(tasks) == 4
    assert tasks[0].symbol == "000001.SZ"
    assert tasks[0].start == pd.Timestamp("2026-07-17 14:55:00")
    assert tasks[0].end == pd.Timestamp("2026-07-17 15:00:00")
    assert tasks[2].start == pd.Timestamp("2026-07-20 09:35:00")
    assert tasks[2].end == pd.Timestamp("2026-07-20 09:40:00")


def test_plan_deduplicates_symbols():
    tasks = build_minute_bar_backfill_plan(
        symbols=["000001.sz", "000001.SZ"],
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:40:00",
        source="akshare",
        is_trade_day=weekday,
    )
    assert len(tasks) == 1
    assert tasks[0].symbol == "000001.SZ"


def test_task_and_job_ids_are_stable():
    first = build_minute_bar_backfill_plan(
        symbols=["000001.SZ"],
        frequency="5min",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:40:00",
        source="akshare",
        adjust="raw",
        is_trade_day=weekday,
    )
    second = build_minute_bar_backfill_plan(
        symbols=["000001.sz"],
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:40:00",
        source="AKSHARE",
        adjust=None,
        is_trade_day=weekday,
    )
    assert first[0].task_id == second[0].task_id

    first_job = make_backfill_job_id(
        symbols=["600000.SH", "000001.SZ"],
        frequency="5m",
        start="2026-07-17",
        end="2026-07-17 15:00:00",
        source="akshare",
        adjust=None,
    )
    second_job = make_backfill_job_id(
        symbols=["000001.sz", "600000.sh"],
        frequency="5min",
        start="2026-07-17",
        end="2026-07-17 15:00:00",
        source="AKSHARE",
        adjust="raw",
    )
    assert first_job == second_job
