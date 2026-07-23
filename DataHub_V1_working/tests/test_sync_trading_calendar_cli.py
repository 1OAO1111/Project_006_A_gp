from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import scripts.sync_trading_calendar as cli
from src.trading_calendar_sync import TradingCalendarSyncResult


def _make_result(**overrides):
    defaults = {
        "status": "success",
        "source": "fake",
        "output_path": "/tmp/cal.csv",
        "started_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:00:01+00:00",
        "duration_ms": 1000,
        "start_date": "2020-01-01",
        "end_date": "2027-01-01",
        "row_count": 365,
        "trading_day_count": 260,
        "updated": True,
        "backup_path": None,
        "error_type": None,
        "error_message": None,
    }
    defaults.update(overrides)
    return TradingCalendarSyncResult(**defaults)


class FakeSync:
    def __init__(self, result=None):
        self.result = result or _make_result()
        self.called = False
        self.call_args = None
        self.call_kwargs = None

    def __call__(self, *args, **kwargs):
        self.called = True
        self.call_args = args
        self.call_kwargs = kwargs
        return self.result


def test_default_args(tmp_path, capsys):
    cal = tmp_path / "calendar.csv"
    syncer = FakeSync()
    with patch("scripts.sync_trading_calendar.sync_trading_calendar", syncer):
        code = cli.main(["--output", str(cal)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "success"


def test_force_flag(tmp_path, capsys):
    cal = tmp_path / "calendar.csv"
    syncer = FakeSync(_make_result(status="success", updated=True))
    with patch("scripts.sync_trading_calendar.sync_trading_calendar", syncer):
        code = cli.main(["--output", str(cal), "--force"])
    assert code == 0
    assert syncer.called is True  # force means it was called


def test_validate_only_success(tmp_path, capsys):
    cal = tmp_path / "calendar.csv"
    cal.write_text("date,is_trading_day\n2026-01-01,false\n", encoding="utf-8")
    code = cli.main(["--validate-only", "--output", str(cal)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "valid"
    assert payload["row_count"] == 1


def test_validate_only_missing(tmp_path, capsys):
    cal = tmp_path / "missing.csv"
    code = cli.main(["--validate-only", "--output", str(cal)])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "missing"


def test_custom_start_end(tmp_path, capsys):
    cal = tmp_path / "calendar.csv"
    syncer = FakeSync()
    with patch("scripts.sync_trading_calendar.sync_trading_calendar", syncer):
        cli.main([
            "--output", str(cal),
            "--start-date", "2025-01-01",
            "--end-date", "2026-12-31",
        ])
    assert syncer.called is True
    assert syncer.call_kwargs.get("sync_start") == "2025-01-01"


def test_stdout_is_valid_json(tmp_path, capsys):
    cal = tmp_path / "calendar.csv"
    syncer = FakeSync()
    with patch("scripts.sync_trading_calendar.sync_trading_calendar", syncer):
        cli.main(["--output", str(cal)])
    out = capsys.readouterr().out
    payload = json.loads(out)  # should not raise
    assert isinstance(payload, dict)


@pytest.mark.parametrize(
    "status,expected_code",
    [
        ("success", 0),
        ("not_needed", 0),
        ("fallback_existing", 1),
        ("failed", 2),
    ],
)
def test_exit_codes_by_status(status, expected_code, tmp_path, capsys):
    cal = tmp_path / "calendar.csv"
    syncer = FakeSync(_make_result(status=status))
    with patch("scripts.sync_trading_calendar.sync_trading_calendar", syncer):
        code = cli.main(["--output", str(cal)])
    assert code == expected_code