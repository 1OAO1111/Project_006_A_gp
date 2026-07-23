from __future__ import annotations

import pandas as pd
import pytest

from src.jobs.trading_day_guard import (
    TradingDayGuard,
    check_minute_data_readiness,
)


class FakeHub:
    def __init__(self, responses=None, errors=None):
        self.responses = responses or {}
        self.errors = errors or {}
        self.calls = []

    def get_bars(self, **kwargs):
        self.calls.append(kwargs)
        symbol = kwargs["symbol"]
        if symbol in self.errors:
            raise self.errors[symbol]
        return self.responses.get(symbol, pd.DataFrame())


def frame(dt):
    return pd.DataFrame({"datetime": [dt]})


def test_calendar_true_has_priority(tmp_path):
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("date,is_trading_day\n2026-07-20,true\n", encoding="utf-8")
    hub = FakeHub()
    decision = TradingDayGuard(hub, calendar_file=calendar).decide("2026-07-20")
    assert decision.status == "trading_day"
    assert hub.calls == []


def test_calendar_false_has_priority(tmp_path):
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("date,is_trading_day\n2026-07-20,no\n", encoding="utf-8")
    decision = TradingDayGuard(FakeHub(), calendar_file=calendar).decide("2026-07-20")
    assert decision.status == "non_trading_day"


@pytest.mark.parametrize("value", ["2026-07-18", "2026-07-19"])
def test_weekend_does_not_call_hub(value):
    hub = FakeHub()
    decision = TradingDayGuard(hub).decide(value)
    assert decision.status == "non_trading_day"
    assert decision.reason == "weekend"
    assert hub.calls == []


def test_weekday_probe_with_data_is_trading_day():
    hub = FakeHub(responses={"000001.SZ": frame("2026-07-20 15:00")})
    guard = TradingDayGuard(hub, probe_symbols=["600519.SH", "000001.SZ"])
    decision = guard.decide("2026-07-20")
    assert decision.status == "trading_day"
    assert decision.evidence_symbols == ("000001.SZ",)


def test_all_empty_weekday_is_unknown():
    decision = TradingDayGuard(FakeHub()).decide("2026-07-20")
    assert decision.status == "unknown"


def test_all_errors_weekday_is_unknown():
    symbols = ["600519.SH", "000001.SZ"]
    errors = {symbol: RuntimeError("down") for symbol in symbols}
    decision = TradingDayGuard(
        FakeHub(errors=errors), probe_symbols=symbols
    ).decide("2026-07-20")
    assert decision.status == "unknown"


def test_duplicate_calendar_date_raises(tmp_path):
    calendar = tmp_path / "calendar.csv"
    calendar.write_text(
        "date,is_trading_day\n2026-07-20,true\n2026-07-20,false\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate"):
        TradingDayGuard(FakeHub(), calendar_file=calendar).decide("2026-07-20")


def test_invalid_calendar_bool_raises(tmp_path):
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("date,is_trading_day\n2026-07-20,maybe\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid is_trading_day"):
        TradingDayGuard(FakeHub(), calendar_file=calendar).decide("2026-07-20")


def test_missing_calendar_falls_back(tmp_path):
    hub = FakeHub(responses={"600519.SH": frame("2026-07-20 15:00")})
    decision = TradingDayGuard(
        hub, calendar_file=tmp_path / "missing.csv"
    ).decide("2026-07-20")
    assert decision.status == "trading_day"


@pytest.mark.parametrize(
    "latest,expected",
    [
        ("2026-07-20 15:00:00", "ready"),
        ("2026-07-20 14:55:00", "ready"),
        ("2026-07-20 14:54:00", "not_ready"),
    ],
)
def test_readiness_cutoff(latest, expected):
    hub = FakeHub(responses={"600519.SH": frame(latest)})
    result = check_minute_data_readiness(
        hub,
        trade_date="2026-07-20",
        source="free_stockdb",
        probe_symbols=["600519.SH"],
    )
    assert result.status == expected
    assert hub.calls[0]["force_refresh"] is True


def test_readiness_empty_is_not_ready():
    result = check_minute_data_readiness(
        FakeHub(),
        trade_date="2026-07-20",
        source="free_stockdb",
        probe_symbols=["600519.SH"],
    )
    assert result.status == "not_ready"


def test_readiness_invalid_datetime_is_unknown():
    hub = FakeHub(responses={"600519.SH": frame("bad")})
    result = check_minute_data_readiness(
        hub,
        trade_date="2026-07-20",
        source="free_stockdb",
        probe_symbols=["600519.SH"],
    )
    assert result.status == "unknown"


def test_readiness_any_probe_ready_is_ready():
    hub = FakeHub(
        responses={
            "600519.SH": frame("2026-07-20 14:00"),
            "000001.SZ": frame("2026-07-20 14:59"),
        }
    )
    result = check_minute_data_readiness(
        hub,
        trade_date="2026-07-20",
        source="free_stockdb",
        probe_symbols=["600519.SH", "000001.SZ"],
    )
    assert result.status == "ready"
    assert result.ready_symbols == ("000001.SZ",)
