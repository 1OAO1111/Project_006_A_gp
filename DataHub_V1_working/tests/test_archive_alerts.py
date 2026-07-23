from __future__ import annotations

import json
from dataclasses import dataclass
from types import SimpleNamespace

import pytest
import requests

from src.monitoring.archive_alerts import (
    ArchiveAlertService,
    ArchiveAlertSinkError,
    JsonlAlertSink,
    WebhookAlertSink,
    build_alert_event,
)


def result(status="success", exit_code=0, **kwargs):
    payload = dict(
        trade_date="2026-07-20",
        status=status,
        exit_code=exit_code,
        archive_summary={"total": 3, "success": 3, "failed": 0},
        error_type=None,
        error_message=None,
        summary_path="summary.json",
    )
    payload.update(kwargs)
    return SimpleNamespace(**payload)


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_success_default_does_not_alert():
    assert build_alert_event(result()) is None


def test_success_can_alert():
    event = build_alert_event(result(), alert_on_success=True)
    assert event.severity == "info"
    assert event.event_type == "run_success"


def test_skipped_non_trading_day_does_not_alert():
    assert build_alert_event(result("skipped_non_trading_day", 0)) is None


@pytest.mark.parametrize(
    "status,exit_code,severity,event_type",
    [
        ("partial_failure", 1, "warning", "partial_failure"),
        ("provider_failed", 3, "critical", "provider_failed"),
        ("trading_day_unknown", 4, "warning", "trading_day_unknown"),
        ("data_not_ready", 5, "warning", "data_not_ready"),
        ("task_failed", 2, "critical", "task_failed"),
        ("new_failure", 8, "error", "task_failed"),
    ],
)
def test_failure_mapping(status, exit_code, severity, event_type):
    event = build_alert_event(result(status, exit_code))
    assert event.severity == severity
    assert event.event_type == event_type
    assert f"exit_code={exit_code}" in event.message


def test_failed_count_and_error_are_in_message():
    event = build_alert_event(
        result(
            "partial_failure",
            1,
            archive_summary={"failed": 2},
            error_type="RuntimeError",
            error_message="boom",
        )
    )
    assert "failed=2" in event.message
    assert "error_type=RuntimeError" in event.message
    assert "error=boom" in event.message


def test_error_message_truncated_to_2000():
    event = build_alert_event(
        result("task_failed", 2, error_message="x" * 5000)
    )
    assert len(event.error_message) == 2000


def test_dataclass_archive_summary_supported():
    @dataclass
    class Summary:
        failed: int = 2

    event = build_alert_event(
        result("partial_failure", 1, archive_summary=Summary())
    )
    assert event.archive_summary == {"failed": 2}


def test_jsonl_sink_appends_main_and_monthly_files(tmp_path):
    sink = JsonlAlertSink(tmp_path / "alerts")
    event = build_alert_event(result("provider_failed", 3))
    sink.send(event)
    sink.send(event)
    main = read_jsonl(tmp_path / "alerts" / "alerts.jsonl")
    monthly = read_jsonl(tmp_path / "alerts" / f"{event.created_at[:7]}.jsonl")
    assert len(main) == 2
    assert len(monthly) == 2
    assert main[0]["event_id"] == event.event_id


def test_jsonl_sink_wraps_write_errors(tmp_path, monkeypatch):
    sink = JsonlAlertSink(tmp_path / "alerts")
    event = build_alert_event(result("provider_failed", 3))
    monkeypatch.setattr(
        "src.monitoring.archive_alerts._append_jsonl",
        lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")),
    )
    with pytest.raises(ArchiveAlertSinkError, match="disk full"):
        sink.send(event)


class FakeResponse:
    def __init__(self, error=None):
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error


class FakeSession:
    def __init__(self, *, error=None, response_error=None):
        self.error = error
        self.response_error = response_error
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return FakeResponse(self.response_error)


def test_webhook_request_shape():
    session = FakeSession()
    sink = WebhookAlertSink(
        url="https://example.invalid/hook",
        timeout_seconds=7,
        session=session,
    )
    event = build_alert_event(result("provider_failed", 3))
    sink.send(event)
    url, kwargs = session.calls[0]
    assert url == "https://example.invalid/hook"
    assert kwargs["timeout"] == 7
    assert kwargs["json"]["event_id"] == event.event_id
    assert kwargs["json"]["event_type"] == "provider_failed"
    assert "summary_path" not in kwargs["json"]


def test_webhook_timeout_is_raised_without_url_leak():
    url = "https://secret.example/token-123"
    session = FakeSession(error=requests.Timeout(f"timeout calling {url}"))
    sink = WebhookAlertSink(url=url, session=session)
    event = build_alert_event(result("provider_failed", 3))
    with pytest.raises(ArchiveAlertSinkError) as exc_info:
        sink.send(event)
    assert url not in str(exc_info.value)
    assert "<redacted-url>" in str(exc_info.value)


def test_empty_webhook_url_rejected():
    with pytest.raises(ValueError):
        WebhookAlertSink(url="")


def test_non_positive_webhook_timeout_rejected():
    with pytest.raises(ValueError):
        WebhookAlertSink(url="https://example.invalid", timeout_seconds=0)


class RecordingSink:
    def __init__(self, error=None):
        self.events = []
        self.error = error

    def send(self, event):
        self.events.append(event)
        if self.error:
            raise self.error


def test_one_sink_failure_does_not_block_other_sink(tmp_path):
    bad = RecordingSink(RuntimeError("broken"))
    good = RecordingSink()
    service = ArchiveAlertService(
        sinks=[bad, good], state_dir=tmp_path / "alerts"
    )
    outcomes = service.process_run_result(result("provider_failed", 3))
    assert [item["status"] for item in outcomes] == ["failed", "success"]
    assert len(good.events) == 1
    errors = read_jsonl(tmp_path / "alerts" / "notifier_errors.jsonl")
    assert errors[0]["sink"] == "RecordingSink"


def test_alert_failure_does_not_modify_run_result(tmp_path):
    original = result("provider_failed", 3)
    before = dict(vars(original))
    service = ArchiveAlertService(
        sinks=[RecordingSink(RuntimeError("broken"))],
        state_dir=tmp_path / "alerts",
    )
    service.process_run_result(original)
    assert vars(original) == before


def test_failure_then_success_generates_recovered_once(tmp_path):
    sink = RecordingSink()
    service = ArchiveAlertService(sinks=[sink], state_dir=tmp_path / "alerts")
    service.process_run_result(result("provider_failed", 3))
    service.process_run_result(result("success", 0, trade_date="2026-07-21"))
    service.process_run_result(result("success", 0, trade_date="2026-07-22"))
    assert [event.event_type for event in sink.events] == [
        "provider_failed",
        "recovered",
    ]
    state = json.loads(
        (tmp_path / "alerts" / "alert_state.json").read_text(encoding="utf-8")
    )
    assert state["last_run_status"] == "success"
    assert state["last_run_trade_date"] == "2026-07-22"


def test_skipped_day_does_not_clear_failure_state(tmp_path):
    sink = RecordingSink()
    service = ArchiveAlertService(sinks=[sink], state_dir=tmp_path / "alerts")
    service.process_run_result(result("provider_failed", 3))
    before = json.loads(
        (tmp_path / "alerts" / "alert_state.json").read_text(encoding="utf-8")
    )
    assert service.process_run_result(
        result("skipped_non_trading_day", 0, trade_date="2026-07-21")
    ) == []
    after = json.loads(
        (tmp_path / "alerts" / "alert_state.json").read_text(encoding="utf-8")
    )
    assert after == before
    service.process_run_result(result("success", 0, trade_date="2026-07-22"))
    assert sink.events[-1].event_type == "recovered"


def test_alert_state_is_atomically_replaced(tmp_path):
    service = ArchiveAlertService(sinks=[], state_dir=tmp_path / "alerts")
    service.process_run_result(result("provider_failed", 3))
    assert (tmp_path / "alerts" / "alert_state.json").is_file()
    assert list((tmp_path / "alerts").glob("*.tmp")) == []


def test_corrupt_alert_state_is_backed_up_and_recovered(tmp_path):
    alert_dir = tmp_path / "alerts"
    alert_dir.mkdir()
    (alert_dir / "alert_state.json").write_text("{broken", encoding="utf-8")
    service = ArchiveAlertService(sinks=[], state_dir=alert_dir)
    service.process_run_result(result("provider_failed", 3))
    assert list(alert_dir.glob("alert_state.corrupt.*.json"))
    state = json.loads((alert_dir / "alert_state.json").read_text(encoding="utf-8"))
    assert state["last_run_status"] == "provider_failed"


def test_webhook_url_not_written_to_notifier_errors(tmp_path):
    url = "https://secret.example/token-123"
    session = FakeSession(error=requests.Timeout(f"timeout calling {url}"))
    service = ArchiveAlertService(
        sinks=[WebhookAlertSink(url=url, session=session)],
        state_dir=tmp_path / "alerts",
    )
    outcomes = service.process_run_result(result("provider_failed", 3))
    assert outcomes[0]["status"] == "failed"
    content = (tmp_path / "alerts" / "notifier_errors.jsonl").read_text(
        encoding="utf-8"
    )
    assert url not in content
