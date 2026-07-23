"""Tests for trading calendar sync - lock mechanism and validation."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest


@pytest.fixture
def tmp_lock_file(tmp_path):
    return tmp_path / "test.sync.lock"


@pytest.fixture
def tmp_calendar_file(tmp_path):
    return tmp_path / "trading_calendar.csv"


@pytest.fixture
def mock_provider():
    provider = MagicMock()
    provider.name = "mock"
    df = pd.DataFrame({
        "trade_date": [
            datetime(2024, 1, 1).date(),
            datetime(2024, 1, 2).date(),
            datetime(2024, 1, 3).date(),
        ],
        "is_trading_day": [True, True, True],
    })
    provider.fetch_calendar.return_value = df
    return provider


class TestLockAcquireRelease:
    def test_acquire_creates_lock_file(self, tmp_lock_file):
        from src.trading_calendar_sync import _acquire_file_lock, _LockHandle

        with _acquire_file_lock(tmp_lock_file, timeout=1.0) as handle:
            assert isinstance(handle, _LockHandle)
            assert tmp_lock_file.exists(), "Lock file should exist after acquire"
            assert tmp_lock_file.stat().st_size > 0

    def test_release_removes_lock_file(self, tmp_lock_file):
        from src.trading_calendar_sync import (
            _acquire_file_lock,
            _LockHandle,
            _release_file_lock,
        )

        handle = None
        with _acquire_file_lock(tmp_lock_file, timeout=1.0) as h:
            handle = h
            assert tmp_lock_file.exists()

        assert not tmp_lock_file.exists(), "Lock file should be removed after release"

    def test_context_manager_releases_on_exception(self, tmp_lock_file):
        """Verify lock is released even when exception occurs inside context."""
        from src.trading_calendar_sync import _acquire_file_lock

        exc_raised = False
        try:
            with _acquire_file_lock(tmp_lock_file, timeout=1.0) as h:
                assert tmp_lock_file.exists()
                raise ValueError("test error")
        except ValueError:
            exc_raised = True

        assert exc_raised, "ValueError should have been raised"
        assert not tmp_lock_file.exists(), "Lock should be released on exception"

    def test_release_only_deletes_own_lock(self, tmp_lock_file):
        from src.trading_calendar_sync import _LockHandle, _release_file_lock

        tmp_lock_file.write_text(
            json.dumps({"pid": 99999, "ts": datetime.now(timezone.utc).isoformat(), "token": "other"}),
            encoding="utf-8",
        )
        assert tmp_lock_file.exists()

        fake_handle = _LockHandle(
            lock_path=str(tmp_lock_file.resolve()),
            pid=88888,
            created_at=datetime.now(timezone.utc).isoformat(),
            token="fake",
        )
        _release_file_lock(fake_handle)

        assert tmp_lock_file.exists(), "Should not delete lock owned by another process"

    def test_stale_lock_is_recovered(self, tmp_lock_file):
        from src.trading_calendar_sync import _acquire_file_lock

        old_time = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()
        tmp_lock_file.write_text(
            json.dumps({"pid": 12345, "ts": old_time, "token": "stale"}),
            encoding="utf-8",
        )
        assert tmp_lock_file.exists()

        with _acquire_file_lock(tmp_lock_file, timeout=2.0) as handle:
            assert tmp_lock_file.exists()
            assert handle.pid == os.getpid()

        assert not tmp_lock_file.exists()

    def test_consecutive_acquires_succeed(self, tmp_lock_file):
        from src.trading_calendar_sync import _acquire_file_lock

        with _acquire_file_lock(tmp_lock_file, timeout=1.0):
            pass

        with _acquire_file_lock(tmp_lock_file, timeout=1.0):
            pass

    def test_blocking_on_active_lock(self, tmp_lock_file):
        from src.trading_calendar_sync import _acquire_file_lock

        with _acquire_file_lock(tmp_lock_file, timeout=5.0):
            with pytest.raises(TimeoutError):
                ctx = _acquire_file_lock(tmp_lock_file, timeout=1.0)
                ctx.__enter__()


class TestSyncCalendarLocking:
    def test_sync_completes_and_releases_lock(self, tmp_calendar_file, tmp_lock_file, mock_provider):
        from src.trading_calendar_sync import sync_trading_calendar

        result = sync_trading_calendar(
            output_path=tmp_calendar_file,
            provider=mock_provider,
            sync_start="2024-01-01",
            sync_end="2024-12-31",
            future_days=30,
            auto_sync=False,
            lock_path=tmp_lock_file,
        )

        assert result.status == "success"
        assert tmp_calendar_file.exists()
        assert not tmp_lock_file.exists(), "Lock should be released after successful sync"

    def test_sync_releases_lock_on_provider_error(self, tmp_calendar_file, tmp_lock_file):
        from src.trading_calendar_sync import sync_trading_calendar

        failing_provider = MagicMock()
        failing_provider.name = "failing"
        failing_provider.fetch_calendar.side_effect = RuntimeError("network error")

        result = sync_trading_calendar(
            output_path=tmp_calendar_file,
            provider=failing_provider,
            sync_start="2024-01-01",
            sync_end="2024-12-31",
            future_days=30,
            auto_sync=False,
            lock_path=tmp_lock_file,
        )

        assert result.status in ("failed", "fallback_existing")
        assert not tmp_lock_file.exists(), "Lock should be released even on provider error"


class TestValidateOnly:
    def test_validate_missing_file(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        result = validate_only(tmp_path / "nonexistent.csv")
        assert result["status"] == "missing"
        assert len(result["errors"]) > 0

    def test_validate_empty_file(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        empty = tmp_path / "empty.csv"
        empty.touch()
        result = validate_only(empty)
        assert result["status"] == "invalid"
        assert any("empty" in e.lower() for e in result["errors"])

    def test_validate_valid_calendar(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-01,true\n"
            "2024-01-02,true\n"
        )
        result = validate_only(csv_path)
        assert result["status"] == "valid", f"Expected valid but got errors: {result['errors']}"
        assert result["row_count"] == 2
        assert result["trading_day_count"] == 2
        assert result["first_date"] == "2024-01-01"
        assert result["last_date"] == "2024-01-02"

    def test_validate_weekend_as_trading_day(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-05,true\n"
            "2024-01-06,true\n"
            "2024-01-07,false\n"
        )
        result = validate_only(csv_path)
        assert result["status"] == "invalid"
        assert any("weekend" in e.lower() for e in result["errors"])

    def test_validate_duplicate_dates(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-01,true\n"
            "2024-01-01,false\n"
            "2024-01-02,true\n"
        )
        result = validate_only(csv_path)
        # Note: pandas may handle some duplicates; the key is that status is invalid
        assert result["status"] == "invalid"

    def test_validate_date_gap(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-01,true\n"
            "2024-01-03,true\n"
        )
        result = validate_only(csv_path)
        assert result["status"] == "invalid"
        assert any("gap" in e.lower() for e in result["errors"])

    def test_validate_nonascending_dates(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-02,true\n"
            "2024-01-01,true\n"
        )
        result = validate_only(csv_path)
        assert result["status"] == "invalid"
        assert any("ascending" in e.lower() or "order" in e.lower() for e in result["errors"])

    def test_validate_invalid_boolean(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-01,maybe\n"
        )
        result = validate_only(csv_path)
        assert result["status"] == "invalid"
        assert any("invalid" in e.lower() or "boolean" in e.lower() for e in result["errors"])

    def test_validate_with_trade_date_column(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text(
            "trade_date,is_trading_day\n"
            "2024-01-01,true\n"
            "2024-01-02,true\n"
        )
        result = validate_only(csv_path)
        assert result["status"] == "valid"

    def test_validate_missing_columns(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        csv_path.write_text("foo,bar\n1,2\n")
        result = validate_only(csv_path)
        assert result["status"] == "invalid"
        assert any("missing" in e.lower() for e in result["errors"])

    def test_validate_output_includes_coverage_info(self, tmp_path):
        from src.trading_calendar_sync import validate_only

        csv_path = tmp_path / "calendar.csv"
        # Use a range of consecutive dates (every day)
        csv_path.write_text(
            "date,is_trading_day\n"
            "2024-01-01,true\n"
            "2024-01-02,true\n"
            "2024-01-03,true\n"
        )
        result = validate_only(csv_path)
        assert result["first_date"] == "2024-01-01", f"Got: {result}"
        assert result["last_date"] == "2024-01-03", f"Got: {result}"
