from __future__ import annotations

import json
from types import SimpleNamespace

import scripts.run_daily_archive as cli


class FakeRunner:
    def __init__(self, exit_code=0, status="success"):
        self.exit_code = exit_code
        self.status = status
        self.calls = []

    def run(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            trade_date=kwargs["trade_date"],
            status=self.status,
            exit_code=self.exit_code,
            started_at="start",
            finished_at="finish",
            duration_ms=1,
            provider_status="already_running",
            trading_day_status="trading_day",
            readiness_status="ready",
            archive_summary={},
            error_type=None,
            error_message=None,
            summary_path="summary.json",
        )


class FakeHub:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeProvider:
    def close(self):
        pass


def install_runtime(monkeypatch, runner, monitoring=None):
    hub = FakeHub()
    monkeypatch.setattr(cli, "load_symbols_file", lambda path: ["000001.SZ"])
    monkeypatch.setattr(
        cli, "_build_runtime", lambda args: (runner, hub, FakeProvider())
    )
    monkeypatch.setattr(
        cli,
        "_run_monitoring",
        monitoring or (lambda result, args: {
            "alerts": [],
            "dashboard": {"status": "success", "output_path": "index.html"},
            "monitoring_errors": [],
        }),
    )
    return hub


def test_parser_defaults():
    args = cli.build_parser().parse_args([])
    assert args.source == "auto"
    assert args.provider_source == "free_stockdb"


def test_explicit_date_passed_to_runner(monkeypatch, capsys):
    runner = FakeRunner()
    install_runtime(monkeypatch, runner)
    code = cli.main(["--trade-date", "2026-07-20", "--symbols-file", "x.txt"])
    assert code == 0
    assert runner.calls[0]["trade_date"] == "2026-07-20"
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "success"


def test_options_forwarded(monkeypatch):
    runner = FakeRunner()
    install_runtime(monkeypatch, runner)
    cli.main(
        [
            "--trade-date", "2026-07-20",
            "--symbols-file", "x.txt",
            "--source", "free_stockdb",
            "--max-symbols", "2",
            "--no-resume",
            "--no-force-refresh",
            "--skip-provider-start",
            "--skip-trading-day-guard",
            "--skip-readiness-check",
            "--stop-provider-after-run",
        ]
    )
    call = runner.calls[0]
    assert call["source"] == "free_stockdb"
    assert call["max_symbols"] == 2
    assert call["resume"] is False
    assert call["force_refresh"] is False
    assert call["skip_provider_start"] is True
    assert call["skip_trading_day_guard"] is True
    assert call["skip_readiness_check"] is True
    assert call["stop_provider_after_run"] is True


def test_exit_codes_propagate(monkeypatch):
    for code, status in [(1, "partial_failure"), (3, "provider_failed"), (4, "trading_day_unknown"), (5, "data_not_ready")]:
        runner = FakeRunner(code, status)
        install_runtime(monkeypatch, runner)
        assert cli.main(["--trade-date", "2026-07-20", "--symbols-file", "x.txt"]) == code


def test_symbols_file_error_returns_2(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "load_symbols_file", lambda path: (_ for _ in ()).throw(FileNotFoundError("missing"))
    )
    monkeypatch.setattr(
        cli,
        "_run_monitoring",
        lambda result, args: {
            "alerts": [],
            "dashboard": {"status": "skipped", "output_path": None},
            "monitoring_errors": [],
        },
    )
    code = cli.main(["--trade-date", "2026-07-20", "--symbols-file", "missing.txt"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error_type"] == "FileNotFoundError"


def test_parser_has_monitoring_flags():
    args = cli.build_parser().parse_args(["--skip-alerts", "--skip-dashboard"])
    assert args.skip_alerts is True
    assert args.skip_dashboard is True


def test_monitoring_output_is_in_stdout(monkeypatch, capsys):
    runner = FakeRunner()
    install_runtime(monkeypatch, runner)
    assert cli.main(["--trade-date", "2026-07-20", "--symbols-file", "x.txt"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["monitoring"]["dashboard"]["status"] == "success"
    assert payload["monitoring"]["alerts"] == []


def test_monitoring_receives_skip_flags(monkeypatch):
    captured = {}

    def monitoring(result, args):
        captured["skip_alerts"] = args.skip_alerts
        captured["skip_dashboard"] = args.skip_dashboard
        return {
            "alerts": [],
            "dashboard": {"status": "skipped", "output_path": None},
            "monitoring_errors": [],
        }

    runner = FakeRunner()
    install_runtime(monkeypatch, runner, monitoring=monitoring)
    code = cli.main([
        "--trade-date", "2026-07-20",
        "--symbols-file", "x.txt",
        "--skip-alerts",
        "--skip-dashboard",
    ])
    assert code == 0
    assert captured == {"skip_alerts": True, "skip_dashboard": True}


def test_monitoring_failure_does_not_change_archive_exit_code(monkeypatch, capsys):
    def monitoring(result, args):
        return {
            "alerts": [{"status": "failed"}],
            "dashboard": {"status": "failed"},
            "monitoring_errors": [{"component": "dashboard"}],
        }

    runner = FakeRunner(1, "partial_failure")
    install_runtime(monkeypatch, runner, monitoring=monitoring)
    assert cli.main(["--trade-date", "2026-07-20", "--symbols-file", "x.txt"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "partial_failure"
    assert payload["monitoring"]["dashboard"]["status"] == "failed"
