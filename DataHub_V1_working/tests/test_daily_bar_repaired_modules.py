from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src.baostock_daily_bar_provider import BaostockDailyBarProvider
from src.daily_bar_adjustment import (
    apply_daily_bar_adjustment,
    build_daily_bar_adjustment_factors,
    evaluate_daily_bar_adjustment_quality,
)
from src.daily_bar_batch_update import (
    load_symbols_file,
    run_daily_bar_batch_update,
    write_daily_bar_batch_update_report,
)
from src.daily_bar_repair_audit_reader import (
    get_latest_repair_audit_report_path,
    list_repair_audit_reports,
    load_latest_repair_audit_report,
    summarize_repair_audit_reports,
)
from src.daily_bar_service import DailyBarService
from src.daily_bar_store import DailyBarStore


def sample_bars():
    return pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000001.SZ", "000001.SZ"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "open": [10.0, 9.1, 9.4],
            "high": [10.5, 9.6, 9.8],
            "low": [9.8, 8.9, 9.2],
            "close": [10.0, 9.5, 9.6],
            "preclose": [9.8, 9.0, 9.5],
            "volume": [1000, 1200, 1300],
            "amount": [10000, 11000, 12000],
            "adjustflag": ["3", "3", "3"],
            "source": ["fake", "fake", "fake"],
        }
    )


def test_store_upserts_and_reads(tmp_path):
    store = DailyBarStore(tmp_path / "bars.sqlite")
    try:
        assert store.save_daily_bars(sample_bars()) == 3
        changed = sample_bars().iloc[[1]].copy()
        changed["close"] = 9.7
        assert store.upsert_daily_bars(changed) == 1
        loaded = store.get_daily_bars("000001.SZ", "2024-01-02", "2024-01-04", adjustflag="3")
        assert len(loaded) == 3
        assert loaded.loc[loaded["trade_date"] == pd.Timestamp("2024-01-03"), "close"].iloc[0] == 9.7
        assert store.get_latest_trade_date("000001.SZ", adjustflag="3") == pd.Timestamp("2024-01-04")
    finally:
        store.close()


def test_adjustment_handles_ex_right_and_preserves_volume_amount():
    bars = sample_bars()
    factors = build_daily_bar_adjustment_factors(bars)
    assert factors["qfq_factor"].iloc[-1] == pytest.approx(1.0)
    assert factors["hfq_factor"].iloc[0] == pytest.approx(1.0)
    # 2024-01-03 preclose=9 versus previous raw close=10 => old price scales by 0.9 in qfq.
    assert factors["qfq_factor"].iloc[0] == pytest.approx(0.9)
    adjusted = apply_daily_bar_adjustment(bars, adjust="qfq", keep_raw=True)
    assert adjusted["close"].iloc[0] == pytest.approx(9.0)
    assert adjusted["volume"].tolist() == bars["volume"].tolist()
    assert adjusted["amount"].tolist() == bars["amount"].tolist()
    assert adjusted["raw_close"].tolist() == bars["close"].tolist()
    assert evaluate_daily_bar_adjustment_quality(bars, adjust="qfq")["ok"] is True


def test_adjust_none_does_not_require_preclose():
    bars = sample_bars().drop(columns=["preclose"])
    adjusted = apply_daily_bar_adjustment(bars, adjust="none")
    assert adjusted["close"].tolist() == bars["close"].tolist()
    assert (adjusted["adjustment_factor"] == 1.0).all()


def test_batch_update_retries_and_writes_report(tmp_path):
    attempts = {}

    def update_func(*, symbol, start_date, end_date):
        attempts[symbol] = attempts.get(symbol, 0) + 1
        if symbol == "000001.SZ" and attempts[symbol] == 1:
            raise RuntimeError("temporary")
        return pd.DataFrame({"x": [1, 2]})

    report = run_daily_bar_batch_update(
        symbols=["000001.SZ", "000001.SZ", "600000.SH"],
        start_date="2024-01-01",
        end_date="2024-01-31",
        update_func=update_func,
        batch_size=1,
        max_retries=1,
    )
    assert report["ok"] is True
    assert report["requested_count"] == 2
    assert report["succeeded_count"] == 2
    assert report["rows"] == 4
    output = write_daily_bar_batch_update_report(report, tmp_path / "report.json")
    assert json.loads(Path(output).read_text())["ok"] is True


def test_symbols_file_supports_comments_commas_and_dedup(tmp_path):
    path = tmp_path / "symbols.txt"
    path.write_text("000001.SZ,600000.SH\n# note\n000001.SZ\n", encoding="utf-8")
    assert load_symbols_file(path) == ["000001.SZ", "600000.SH"]


def test_repair_audit_reader_lists_latest_and_summarizes(tmp_path):
    first = tmp_path / "repair_1.json"
    second = tmp_path / "repair_2.json"
    first.write_text(json.dumps({"ok": True, "symbol": "000001.SZ", "repaired_rows": 2}), encoding="utf-8")
    second.write_text(json.dumps({"ok": False, "symbol": "600000.SH", "failed": ["x"]}), encoding="utf-8")
    first.touch()
    second.touch()
    listing = list_repair_audit_reports(tmp_path)
    assert listing["count"] == 2
    latest = get_latest_repair_audit_report_path(tmp_path)
    assert Path(latest).name in {"repair_1.json", "repair_2.json"}
    assert load_latest_repair_audit_report(tmp_path)["report_path"] == latest
    summary = summarize_repair_audit_reports(tmp_path)
    assert summary["report_count"] == 2
    assert summary["failed_report_count"] == 1
    assert summary["total_repaired_rows"] == 2


class FakeQueryResult:
    fields = [
        "date", "code", "open", "high", "low", "close", "preclose",
        "volume", "amount", "adjustflag", "tradestatus"
    ]

    def __init__(self):
        self.rows = [["2024-01-02", "sz.000001", "10", "11", "9", "10.5", "9.8", "100", "1000", "3", "1"]]
        self.index = -1
        self.error_code = "0"
        self.error_msg = ""

    def next(self):
        self.index += 1
        return self.index < len(self.rows)

    def get_row_data(self):
        return self.rows[self.index]


class FakeLoginResult:
    error_code = "0"
    error_msg = ""


class FakeBaoStock:
    def login(self):
        return FakeLoginResult()

    def logout(self):
        return None

    def query_history_k_data_plus(self, *args, **kwargs):
        return FakeQueryResult()


def test_provider_and_service_end_to_end(tmp_path):
    provider = BaostockDailyBarProvider(FakeBaoStock(), auto_logout=True)
    store = DailyBarStore(tmp_path / "daily.sqlite")
    service = DailyBarService(store=store, provider=provider)
    try:
        frame = service.update_daily_bars("000001.SZ", "2024-01-01", "2024-01-03")
        assert len(frame) == 1
        assert store.count_daily_bars("000001.SZ") == 1
        report = service.get_daily_bar_quality("000001.SZ", "2024-01-01", "2024-01-03")
        assert report["ok"] is True
    finally:
        service.close()
