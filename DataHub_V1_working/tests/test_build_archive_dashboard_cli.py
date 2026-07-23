from __future__ import annotations

import json
from types import SimpleNamespace

import scripts.build_archive_dashboard as cli


class FakeBuilder:
    calls = []
    error = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        FakeBuilder.calls.append(kwargs)

    def build(self):
        if FakeBuilder.error:
            raise FakeBuilder.error
        return SimpleNamespace(
            output_path="dashboard/index.html",
            generated_at="2026-07-22T00:00:00+00:00",
            run_count=3,
            success_count=2,
            failure_count=1,
            latest_status="success",
        )


def setup_function():
    FakeBuilder.calls = []
    FakeBuilder.error = None


def test_parser_defaults():
    args = cli.build_parser().parse_args([])
    assert args.recent_days > 0
    assert args.state_dir
    assert args.dashboard_dir


def test_custom_parameters_and_stdout(monkeypatch, capsys):
    monkeypatch.setattr(cli, "ArchiveDashboardBuilder", FakeBuilder)
    code = cli.main(
        [
            "--state-dir",
            "state",
            "--dashboard-dir",
            "dashboard",
            "--recent-days",
            "60",
        ]
    )
    assert code == 0
    assert FakeBuilder.calls[0] == {
        "archive_state_dir": "state",
        "dashboard_dir": "dashboard",
        "recent_days": 60,
    }
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "success"
    assert payload["run_count"] == 3
    assert payload["output_path"] == "dashboard/index.html"


def test_build_failure_returns_2(monkeypatch, capsys):
    monkeypatch.setattr(cli, "ArchiveDashboardBuilder", FakeBuilder)
    FakeBuilder.error = RuntimeError("boom")
    assert cli.main([]) == 2
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["status"] == "failed"
    assert payload["error_type"] == "RuntimeError"
    assert "Dashboard build failed" in captured.err
