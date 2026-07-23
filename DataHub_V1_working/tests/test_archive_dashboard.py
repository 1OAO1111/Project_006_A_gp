from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

import src.monitoring.archive_dashboard as dashboard_module
from src.monitoring.archive_dashboard import ArchiveDashboardBuilder


FIXED_NOW = datetime(2026, 7, 22, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(dashboard_module, "_utc_now", lambda: FIXED_NOW)


def write_summary(state_dir, trade_date, **overrides):
    date_dir = state_dir / trade_date
    date_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "trade_date": trade_date,
        "status": "success",
        "exit_code": 0,
        "started_at": f"{trade_date}T18:00:00+00:00",
        "finished_at": f"{trade_date}T18:01:00+00:00",
        "duration_ms": 60000,
        "provider": {"status": "already_running"},
        "trading_day": {"status": "trading_day"},
        "readiness": {"status": "ready"},
        "archive_summary": {
            "total": 4,
            "success": 4,
            "empty": 0,
            "failed": 0,
            "skipped": 0,
        },
        "error_type": None,
        "error_message": None,
    }
    payload.update(overrides)
    (date_dir / "run_summary.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    return payload


def build(tmp_path, recent_days=30):
    state = tmp_path / "state"
    dashboard = tmp_path / "dashboard"
    result = ArchiveDashboardBuilder(
        archive_state_dir=state,
        dashboard_dir=dashboard,
        recent_days=recent_days,
    ).build()
    data = json.loads((dashboard / "dashboard_data.json").read_text(encoding="utf-8"))
    html = (dashboard / "index.html").read_text(encoding="utf-8")
    return result, data, html


def test_no_run_records(tmp_path):
    result, data, html = build(tmp_path)
    assert result.run_count == 0
    assert result.latest_status is None
    assert "暂无归档运行记录" in html


def test_single_success(tmp_path):
    write_summary(tmp_path / "state", "2026-07-20")
    result, data, html = build(tmp_path)
    assert result.run_count == 1
    assert result.success_count == 1
    assert result.failure_count == 0
    assert result.latest_status == "success"
    assert data["success_rate"] == 100.0
    assert "status-success" in html


def test_multiple_dates_sort_by_started_at(tmp_path):
    write_summary(tmp_path / "state", "2026-07-19")
    write_summary(tmp_path / "state", "2026-07-21")
    write_summary(
        tmp_path / "state",
        "2026-07-20",
        started_at="2026-07-22T01:00:00+00:00",
    )
    _, data, _ = build(tmp_path)
    assert [run["trade_date"] for run in data["runs"]] == [
        "2026-07-20",
        "2026-07-21",
        "2026-07-19",
    ]


def test_latest_status_and_failure_statistics(tmp_path):
    write_summary(tmp_path / "state", "2026-07-20")
    write_summary(
        tmp_path / "state",
        "2026-07-21",
        status="provider_failed",
        exit_code=3,
        error_type="ProviderError",
        error_message="down",
    )
    write_summary(
        tmp_path / "state",
        "2026-07-22",
        status="skipped_non_trading_day",
        exit_code=0,
    )
    result, data, _ = build(tmp_path)
    assert result.latest_status == "skipped_non_trading_day"
    assert result.success_count == 1
    assert result.failure_count == 1
    assert data["success_rate"] == 50.0
    assert data["latest_success_date"] == "2026-07-20"
    assert data["latest_failure_date"] == "2026-07-21"


def test_archive_summary_none_is_supported(tmp_path):
    write_summary(tmp_path / "state", "2026-07-20", archive_summary=None)
    _, data, html = build(tmp_path)
    assert data["runs"][0]["total"] == ""
    assert "success" in html


def test_corrupt_summary_is_skipped_and_logged(tmp_path):
    state = tmp_path / "state"
    write_summary(state, "2026-07-20")
    broken = state / "2026-07-21"
    broken.mkdir(parents=True)
    (broken / "run_summary.json").write_text("{broken", encoding="utf-8")
    result, data, _ = build(tmp_path)
    assert result.run_count == 1
    errors = (tmp_path / "dashboard" / "dashboard_build_errors.jsonl").read_text(
        encoding="utf-8"
    )
    assert "2026-07-21" in errors


def test_corrupt_summary_does_not_fallback_to_history(tmp_path):
    date_dir = tmp_path / "state" / "2026-07-20"
    (date_dir / "runs").mkdir(parents=True)
    (date_dir / "run_summary.json").write_text("{broken", encoding="utf-8")
    (date_dir / "runs" / "run.json").write_text(
        json.dumps({"trade_date": "2026-07-20", "status": "success"}),
        encoding="utf-8",
    )
    result, _, _ = build(tmp_path)
    assert result.run_count == 0


def test_history_used_when_latest_summary_missing(tmp_path):
    date_dir = tmp_path / "state" / "2026-07-20" / "runs"
    date_dir.mkdir(parents=True)
    for hour, status in [(17, "provider_failed"), (18, "success")]:
        (date_dir / f"run_{hour}.json").write_text(
            json.dumps(
                {
                    "trade_date": "2026-07-20",
                    "status": status,
                    "exit_code": 0 if status == "success" else 3,
                    "started_at": f"2026-07-20T{hour}:00:00+00:00",
                }
            ),
            encoding="utf-8",
        )
    result, data, _ = build(tmp_path)
    assert result.run_count == 1
    assert data["runs"][0]["status"] == "success"


def test_html_escapes_error_text(tmp_path):
    write_summary(
        tmp_path / "state",
        "2026-07-20",
        status="task_failed",
        exit_code=2,
        error_type="<RuntimeError>",
        error_message='<script>alert("x")</script>',
    )
    _, _, html = build(tmp_path)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "&lt;RuntimeError&gt;" in html


def test_recent_days_filters_old_records(tmp_path):
    write_summary(tmp_path / "state", "2026-07-22")
    write_summary(tmp_path / "state", "2026-07-20")
    result, data, _ = build(tmp_path, recent_days=2)
    assert result.run_count == 1
    assert data["runs"][0]["trade_date"] == "2026-07-22"


def test_future_and_invalid_date_directories_skipped(tmp_path):
    write_summary(tmp_path / "state", "2026-07-23")
    invalid = tmp_path / "state" / "processed"
    invalid.mkdir(parents=True)
    (invalid / "run_summary.json").write_text("{broken", encoding="utf-8")
    result, _, _ = build(tmp_path)
    assert result.run_count == 0
    assert not (tmp_path / "dashboard" / "dashboard_build_errors.jsonl").exists()


def test_atomic_output_leaves_no_temp_files(tmp_path):
    write_summary(tmp_path / "state", "2026-07-20")
    build(tmp_path)
    build(tmp_path)
    assert list((tmp_path / "dashboard").glob("*.tmp")) == []
    assert (tmp_path / "dashboard" / "index.html").is_file()
    assert (tmp_path / "dashboard" / "dashboard_data.json").is_file()


def test_recent_failures_limited_to_ten(tmp_path):
    for day in range(10, 22):
        write_summary(
            tmp_path / "state",
            f"2026-07-{day:02d}",
            status="task_failed",
            exit_code=2,
            error_message=f"failure {day}",
        )
    _, data, html = build(tmp_path, recent_days=30)
    assert len(data["recent_failures"]) == 10
    assert html.count('<article class="failure">') == 10


def test_nested_statuses_are_displayed(tmp_path):
    write_summary(
        tmp_path / "state",
        "2026-07-20",
        provider={"status": "started"},
        trading_day={"status": "trading_day"},
        readiness={"status": "ready"},
    )
    _, data, html = build(tmp_path)
    run = data["runs"][0]
    assert run["provider_status"] == "started"
    assert run["trading_day_status"] == "trading_day"
    assert run["readiness_status"] == "ready"
    assert "started" in html


def test_non_positive_recent_days_rejected(tmp_path):
    with pytest.raises(ValueError, match="recent_days"):
        ArchiveDashboardBuilder(
            archive_state_dir=tmp_path,
            dashboard_dir=tmp_path / "dashboard",
            recent_days=0,
        )
