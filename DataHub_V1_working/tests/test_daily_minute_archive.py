# -*- coding: utf-8 -*-
"""Tests for daily 1m archive task."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from src.datahub import DataHub
from src.jobs.daily_minute_archive import (
    ArchiveItemResult,
    ArchiveRunSummary,
    DailyMinuteArchiveService,
    append_jsonl,
    load_symbols_file,
    normalize_symbols,
    normalize_trade_date,
    write_json_atomic,
)


class FakeDataHub:
    """Fake DataHub for testing without network access."""

    def __init__(self, responses=None, errors=None):
        self.responses = responses or {}
        self.errors = errors or {}
        self.calls = []

    def get_bars(self, **kwargs):
        self.calls.append(kwargs)

        symbol = kwargs["symbol"]

        if symbol in self.errors:
            raise self.errors[symbol]

        return self.responses.get(
            symbol,
            pd.DataFrame(),
        )


def make_minute_df(trade_date="2026-07-20"):
    """Create a simple minute bar DataFrame for the target date."""
    return pd.DataFrame([
        {
            "symbol": "000001.SZ",
            "datetime": f"{trade_date} 09:31:00",
            "open": 10.0,
            "high": 10.1,
            "low": 9.9,
            "close": 10.05,
            "volume": 100,
            "amount": 1005.0,
            "source": "akshare",
        },
        {
            "symbol": "000001.SZ",
            "datetime": f"{trade_date} 09:32:00",
            "open": 10.05,
            "high": 10.12,
            "low": 10.02,
            "close": 10.10,
            "volume": 120,
            "amount": 1212.0,
            "source": "akshare",
        },
    ])


def make_empty_df():
    """Create an empty DataFrame."""
    return pd.DataFrame()


def make_wrong_date_df():
    """Create DataFrame with wrong date."""
    return pd.DataFrame([
        {
            "symbol": "000001.SZ",
            "datetime": "2026-07-19 15:00:00",
            "open": 10.0,
            "high": 10.1,
            "low": 9.9,
            "close": 10.05,
            "volume": 100,
            "amount": 1005.0,
            "source": "akshare",
        },
    ])


def make_duplicate_dt_df():
    """Create DataFrame with duplicate datetime."""
    return pd.DataFrame([
        {
            "symbol": "000001.SZ",
            "datetime": "2026-07-20 09:31:00",
            "open": 10.0,
            "high": 10.1,
            "low": 9.9,
            "close": 10.05,
            "volume": 100,
            "amount": 1005.0,
            "source": "akshare",
        },
        {
            "symbol": "000001.SZ",
            "datetime": "2026-07-20 09:31:00",
            "open": 10.05,
            "high": 10.12,
            "low": 10.02,
            "close": 10.10,
            "volume": 120,
            "amount": 1212.0,
            "source": "akshare",
        },
    ])


@pytest.fixture
def state_dir(tmp_path):
    """Create a temporary state directory."""
    return tmp_path / "archive_state"


@pytest.fixture
def hub():
    """Create a fake DataHub."""
    return FakeDataHub()


# Test 1: Successful archive
def test_successful_archive(hub, state_dir):
    """Test successful archive of two stocks."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    responses = {
        "000001.SZ": make_minute_df(),
        "600519.SH": make_minute_df("2026-07-20"),
    }
    hub.responses = responses

    summary = service.run(
        symbols=["000001.SZ", "600519.SH"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert len(hub.calls) == 2
    assert hub.calls[0]["freq"] == "1m"
    assert hub.calls[0]["source"] == "akshare"
    assert hub.calls[0]["adjust"] == "none"
    assert hub.calls[0]["force_refresh"] is True

    assert summary.success == 2
    assert summary.failed == 0
    assert summary.empty == 0
    assert summary.skipped == 0

    checkpoint_path = Path(summary.checkpoint_path)
    assert checkpoint_path.exists()

    checkpoint = json.loads(checkpoint_path.read_text(encoding='utf-8'))
    assert set(checkpoint["completed_symbols"]) == {
        "000001.SZ",
        "600519.SH",
    }

    result_log = Path(summary.result_log_path)
    assert result_log.exists()

    lines = result_log.read_text(encoding='utf-8').strip().split("\n")
    assert len(lines) == 2

    for line in lines:
        record = json.loads(line)
        assert record["status"] == "success"


# Test 2: Empty data
def test_empty_data(hub, state_dir):
    """Test archive with empty DataFrame response."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_empty_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary.empty == 1
    assert summary.success == 0
    assert summary.failed == 0

    checkpoint = json.loads(
        Path(summary.checkpoint_path).read_text(encoding='utf-8')
    )
    assert "000001.SZ" in checkpoint["completed_symbols"]

    record = json.loads(
        Path(summary.result_log_path).read_text(encoding='utf-8')
    )
    assert record["status"] == "empty"


# Test 3: Single failure doesn't stop batch
def test_single_failure_doesnt_stop_batch(hub, state_dir):
    """Test that one failed stock doesn't stop the entire batch."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.errors = {
        "000001.SZ": RuntimeError("Network error")
    }
    hub.responses = {
        "600519.SH": make_minute_df()
    }

    summary = service.run(
        symbols=["000001.SZ", "600519.SH"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary.failed == 1
    assert summary.success == 1
    assert len(hub.calls) == 2

    checkpoint = json.loads(
        Path(summary.checkpoint_path).read_text(encoding='utf-8')
    )
    assert "600519.SH" in checkpoint["completed_symbols"]
    assert "000001.SZ" not in checkpoint["completed_symbols"]

    records = [
        json.loads(line)
        for line in Path(
            summary.result_log_path
        ).read_text(encoding='utf-8').strip().split("\n")
    ]
    statuses = [r["status"] for r in records]
    assert "failed" in statuses
    assert "success" in statuses


# Test 4: Resume skips completed
def test_resume_skips_completed(hub, state_dir):
    """Test that resume mode skips already completed stocks."""
    # First run
    service1 = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary1 = service1.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary1.success == 1

    # Second run with new hub
    hub2 = FakeDataHub()
    hub2.responses = {"000001.SZ": make_minute_df()}

    service2 = DailyMinuteArchiveService(
        hub=hub2,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    summary2 = service2.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=True,
        skip_provider_health_check=True,
    )

    assert len(hub2.calls) == 0
    assert summary2.skipped == 1
    assert summary2.success == 0

    last_record = json.loads(
        Path(summary2.result_log_path).read_text(encoding='utf-8').strip().split("\n")[-1]
    )
    assert last_record["status"] == "skipped"


# Test 5: No resume re-runs
def test_no_resume_re_runs(hub, state_dir):
    """Test that resume=False ignores old checkpoint."""
    # Create checkpoint first
    service1 = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary1 = service1.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary1.success == 1

    # Run again with resume=False
    hub2 = FakeDataHub()
    hub2.responses = {"000001.SZ": make_minute_df()}

    service2 = DailyMinuteArchiveService(
        hub=hub2,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    summary2 = service2.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert len(hub2.calls) == 1
    assert summary2.success == 1
    assert summary2.skipped == 0


# Test 6: Wrong date rejected
def test_wrong_date_rejected(hub, state_dir):
    """Test that data outside target date is rejected."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_wrong_date_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary.failed == 1

    # Failed stocks are NOT added to checkpoint,
    # so the checkpoint may not exist at all.
    if Path(summary.checkpoint_path).exists():
        checkpoint = json.loads(
            Path(summary.checkpoint_path).read_text(encoding='utf-8')
        )
        assert "000001.SZ" not in checkpoint["completed_symbols"]

    record = json.loads(
        Path(summary.result_log_path).read_text(encoding='utf-8')
    )
    assert "target date" in record["error_message"].lower() or "expected only" in record["error_message"].lower()


# Test 7: Duplicate datetime rejected
def test_duplicate_datetime_rejected(hub, state_dir):
    """Test that duplicate datetime values are rejected."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_duplicate_dt_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary.failed == 1

    record = json.loads(
        Path(summary.result_log_path).read_text(encoding='utf-8')
    )
    assert "Duplicate" in record["error_message"] or "duplicate" in record["error_message"].lower()


# Test 8: max_symbols limits processing
def test_max_symbols_limits_processing(hub, state_dir):
    """Test that max_symbols limits number of processed symbols."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {
        "000001.SZ": make_minute_df(),
        "600519.SH": make_minute_df(),
    }

    summary = service.run(
        symbols=["000001.SZ", "600519.SH"],
        trade_date="2026-07-20",
        resume=False,
        max_symbols=1,
        skip_provider_health_check=True,
    )

    assert summary.total == 1
    assert summary.success == 1
    assert summary.skipped == 0


# Test 9: State dir creation
def test_state_dir_creation(hub, tmp_path):
    """Test that state_dir is created automatically."""
    new_state_dir = tmp_path / "new_state" / "nested"
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=new_state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert new_state_dir.exists()
    assert summary.success == 1


# Test 10: Source normalization
def test_source_normalization():
    """Test that source names are normalized."""
    service = DailyMinuteArchiveService(
        hub=FakeDataHub(),
        source="AKSHARE",
        state_dir="/tmp/test",
        sleep_seconds=0,
    )
    assert service.source == "akshare"


# Test 11: Sleep seconds validation
def test_sleep_seconds_validation():
    """Test that negative sleep_seconds raises ValueError."""
    with pytest.raises(ValueError):
        DailyMinuteArchiveService(
            hub=FakeDataHub(),
            state_dir="/tmp/test",
            sleep_seconds=-1,
        )


# Test 12: Empty source validation
def test_empty_source_validation():
    """Test that empty source raises ValueError."""
    with pytest.raises(ValueError):
        DailyMinuteArchiveService(
            hub=FakeDataHub(),
            source="",
            state_dir="/tmp/test",
        )


# Test 13: Load symbols from txt file
def test_load_symbols_from_txt(tmp_path):
    """Test loading symbols from a TXT file."""
    txt_path = tmp_path / "symbols.txt"
    txt_path.write_text("000001.SZ\n600519.SH\n# comment\n\n300750.SZ", encoding="utf-8")

    symbols = load_symbols_file(txt_path)
    assert symbols == ["000001.SZ", "600519.SH", "300750.SZ"]


# Test 14: Load symbols from csv file
def test_load_symbols_from_csv(tmp_path):
    """Test loading symbols from a CSV file."""
    csv_path = tmp_path / "symbols.csv"
    csv_path.write_text("symbol\n000001.SZ\n600519.SH\n", encoding="utf-8")

    symbols = load_symbols_file(csv_path)
    assert symbols == ["000001.SZ", "600519.SH"]


# Test 15: CLI default source is auto
def test_cli_default_source_is_auto(monkeypatch):
    """Test that CLI defaults source to auto."""
    from scripts.archive_daily_1m import build_parser

    parser = build_parser()
    args = parser.parse_args([
        "--trade-date", "2026-07-20",
        "--symbols-file", "symbols.txt",
    ])

    assert args.source == "auto"


# Test 16: CLI --skip-provider-health-check flag
def test_cli_skip_health_check_flag(monkeypatch):
    """Test that CLI has --skip-provider-health-check flag."""
    from scripts.archive_daily_1m import build_parser

    parser = build_parser()
    args = parser.parse_args([
        "--trade-date", "2026-07-20",
        "--symbols-file", "symbols.txt",
        "--skip-provider-health-check",
    ])

    assert args.skip_provider_health_check is True


# Test 17: CLI --state-dir defaults to None
def test_cli_state_dir_defaults_to_none(monkeypatch):
    """Test that CLI --state-dir defaults to None (env var fallback)."""
    from scripts.archive_daily_1m import build_parser

    parser = build_parser()
    args = parser.parse_args([
        "--trade-date", "2026-07-20",
        "--symbols-file", "symbols.txt",
    ])

    assert args.state_dir is None


# Test 18: source=free_stockdb passed to DataHub
def test_free_stockdb_source_passed_to_datahub(hub, state_dir):
    """Test that source=free_stockdb is correctly forwarded to DataHub."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="free_stockdb",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert len(hub.calls) == 1
    assert hub.calls[0]["source"] == "free_stockdb"
    assert hub.calls[0]["freq"] == "1m"
    assert hub.calls[0]["adjust"] == "none"
    assert summary.success == 1


# Test 19: source=auto passed to DataHub
def test_auto_source_passed_to_datahub(hub, state_dir):
    """Test that source=auto is correctly forwarded to DataHub."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="auto",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert len(hub.calls) == 1
    assert hub.calls[0]["source"] == "auto"
    assert summary.success == 1


# Test 20: free_stockdb success enters checkpoint
def test_free_stockdb_success_enters_checkpoint(hub, state_dir):
    """Test that free_stockdb successful archive enters checkpoint."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="free_stockdb",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    checkpoint_path = Path(summary.checkpoint_path)
    assert checkpoint_path.exists()

    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    assert "000001.SZ" in checkpoint["completed_symbols"]
    assert checkpoint["source"] == "free_stockdb"


# Test 21: free_stockdb failure writes JSONL but not checkpoint entry
def test_free_stockdb_failure_jsonl_no_checkpoint(hub, state_dir):
    """Test that free_stockdb failure writes failed JSONL but no checkpoint entry."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="free_stockdb",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.errors = {"000001.SZ": RuntimeError("Simulated failure")}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary.failed == 1
    assert summary.success == 0

    records = [
        json.loads(line)
        for line in Path(
            summary.result_log_path
        ).read_text(encoding='utf-8').strip().split("\n")
    ]
    statuses = [r["status"] for r in records]
    assert "failed" in statuses


# Test 22: Health check failure blocks run
def test_health_check_failure_blocks_run(hub, state_dir, monkeypatch):
    """Test that health check failure blocks archive run."""
    from src.providers.free_stockdb_bar_provider import FreeStockDBBarProvider

    original_check = FreeStockDBBarProvider.check_health

    def failing_check(self):
        raise RuntimeError("Service unavailable")

    monkeypatch.setattr(FreeStockDBBarProvider, "check_health", failing_check)

    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    with pytest.raises(RuntimeError, match="health check failed"):
        service.run(
            symbols=["000001.SZ"],
            trade_date="2026-07-20",
            resume=False,
        )


# Test 23: Health check can be skipped
def test_health_check_can_be_skipped(hub, state_dir):
    """Test that skip_provider_health_check bypasses health check."""
    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=state_dir,
        sleep_seconds=0,
    )

    hub.responses = {"000001.SZ": make_minute_df()}

    summary = service.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        resume=False,
        skip_provider_health_check=True,
    )

    assert summary.success == 1


# Test 24: ARCHIVE_STATE_DIR default used when state_dir is None
def test_archive_state_dir_default(hub, tmp_path, monkeypatch):
    """Test that ARCHIVE_STATE_DIR env var is used as default state_dir."""
    from src.config import ARCHIVE_STATE_DIR

    service = DailyMinuteArchiveService(
        hub=hub,
        source="akshare",
        state_dir=None,
        sleep_seconds=0,
    )

    assert service.state_dir == ARCHIVE_STATE_DIR


# Test 25: normalize_trade_date accepts various types
def test_normalize_trade_date_types():
    """Test normalize_trade_date with various input types."""
    assert normalize_trade_date("2026-07-20") == "2026-07-20"
    assert normalize_trade_date(pd.Timestamp("2026-07-20")) == "2026-07-20"


# Test 26: normalize_symbols deduplicates and filters
def test_normalize_symbols_dedup():
    """Test normalize_symbols deduplicates and filters empty values."""
    result = normalize_symbols(["000001.SZ", "", "600519.SH", "000001.SZ", "  "])
    assert result == ["000001.SZ", "600519.SH"]


# Test 27: write_json_atomic and append_jsonl round-trip
def test_json_io_roundtrip(tmp_path):
    """Test write_json_atomic and append_jsonl round-trip."""
    path = tmp_path / "test.json"
    write_json_atomic(path, {"a": 1, "b": 2})

    raw = path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert payload == {"a": 1, "b": 2}

    log_path = tmp_path / "test.jsonl"
    append_jsonl(log_path, {"x": 1})
    append_jsonl(log_path, {"y": 2})

    lines = log_path.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[0]) == {"x": 1}
    assert json.loads(lines[1]) == {"y": 2}


# Test 28: _safe_source_name sanitizes source
def test_safe_source_name():
    """Test _safe_source_name sanitizes non-alphanumeric characters."""
    service = DailyMinuteArchiveService(
        hub=FakeDataHub(),
        source="free-stockdb",
        state_dir="/tmp/test",
    )
    assert service._safe_source_name() == "free_stockdb"


# Test 29: ArchiveRunSummary dataclass
def test_archive_run_summary_fields():
    """Test ArchiveRunSummary dataclass has expected fields."""
    summary = ArchiveRunSummary(
        trade_date="2026-07-20",
        source="akshare",
        total=1,
        success=1,
        empty=0,
        failed=0,
        skipped=0,
        result_log_path="/tmp/results.jsonl",
        checkpoint_path="/tmp/checkpoint.json",
    )
    assert summary.trade_date == "2026-07-20"
    assert summary.total == 1
    assert summary.success == 1


# Test 30: ArchiveItemResult dataclass
def test_archive_item_result_fields():
    """Test ArchiveItemResult dataclass has expected fields."""
    item = ArchiveItemResult(
        symbol="000001.SZ",
        trade_date="2026-07-20",
        source="akshare",
        status="success",
        row_count=240,
        first_datetime="2026-07-20T09:30:00",
        last_datetime="2026-07-20T15:00:00",
        duration_ms=1000,
    )
    assert item.symbol == "000001.SZ"
    assert item.status == "success"
    assert item.row_count == 240


# Test 31: CLI main returns 0 on success
def test_cli_main_success(monkeypatch):
    """Test CLI main returns 0 on success."""
    from scripts.archive_daily_1m import main

    class FakeSummary:
        trade_date = "2026-07-20"
        source = "akshare"
        total = 1
        success = 1
        empty = 0
        failed = 0
        skipped = 0
        result_log_path = "/tmp/results.jsonl"
        checkpoint_path = "/tmp/checkpoint.json"

    def fake_service_run(**kwargs):
        return FakeSummary()

    monkeypatch.setattr(
        "scripts.archive_daily_1m.DailyMinuteArchiveService",
        lambda **kwargs: type(
            "obj",
            (object,),
            {"run": staticmethod(fake_service_run)},
        )(),
    )

    monkeypatch.setattr(
        "scripts.archive_daily_1m.load_symbols_file",
        lambda path: ["000001.SZ"],
    )

    monkeypatch.setattr(
        "scripts.archive_daily_1m.DataHub",
        lambda **kwargs: None,
    )

    result = main(
        [
            "--trade-date",
            "2026-07-20",
            "--symbols-file",
            "symbols.txt",
        ]
    )

    assert result == 0


# Test 32: CLI main returns 2 on exception
def test_cli_main_exception(monkeypatch):
    """Test CLI main returns 2 on exception."""
    from scripts.archive_daily_1m import main

    monkeypatch.setattr(
        "scripts.archive_daily_1m.load_symbols_file",
        lambda path: (_ for _ in ()).throw(RuntimeError("fail")),
    )

    result = main(
        [
            "--trade-date",
            "2026-07-20",
            "--symbols-file",
            "symbols.txt",
        ]
    )

    assert result == 2


# Test 33: CLI passes skip_provider_health_check to service.run
def test_cli_passes_skip_health_check(monkeypatch):
    """Test that CLI passes skip_provider_health_check to service.run."""
    from scripts.archive_daily_1m import main

    captured_kwargs = {}

    class FakeService:
        def run(self, **kwargs):
            captured_kwargs.update(kwargs)
            return type("Summary", (), {
                "trade_date": "2026-07-20",
                "source": "akshare",
                "total": 1,
                "success": 1,
                "empty": 0,
                "failed": 0,
                "skipped": 0,
                "result_log_path": "/tmp/r.jsonl",
                "checkpoint_path": "/tmp/c.json",
            })()

    monkeypatch.setattr(
        "scripts.archive_daily_1m.DailyMinuteArchiveService",
        lambda **kwargs: FakeService(),
    )
    monkeypatch.setattr(
        "scripts.archive_daily_1m.load_symbols_file",
        lambda path: ["000001.SZ"],
    )
    monkeypatch.setattr(
        "scripts.archive_daily_1m.DataHub",
        lambda **kwargs: None,
    )

    main([
        "--trade-date", "2026-07-20",
        "--symbols-file", "symbols.txt",
        "--skip-provider-health-check",
    ])

    assert captured_kwargs.get("skip_provider_health_check") is True
