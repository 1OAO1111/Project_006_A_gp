from __future__ import annotations

import subprocess
from pathlib import Path

from src.jobs.free_stockdb_process import FreeStockDBProcessManager


class FakeProvider:
    def __init__(self, values):
        self.values = list(values)
        self.calls = 0

    def check_health(self):
        self.calls += 1
        value = self.values.pop(0) if self.values else False
        if isinstance(value, Exception):
            raise value
        return value


class FakeProcess:
    def __init__(self, *, pid=123, polls=None, wait_timeout=False):
        self.pid = pid
        self.polls = list(polls or [None])
        self.terminated = False
        self.killed = False
        self.wait_timeout = wait_timeout
        self.wait_calls = 0

    def poll(self):
        return self.polls.pop(0) if self.polls else None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.wait_calls += 1
        if self.wait_timeout and self.wait_calls == 1:
            raise subprocess.TimeoutExpired("stockdb", timeout)
        return 0


class Clock:
    def __init__(self, step=0.1):
        self.value = 0.0
        self.step = step

    def __call__(self):
        value = self.value
        self.value += self.step
        return value


def make_manager(tmp_path, provider, process=None, **kwargs):
    exe = tmp_path / "stockdb.exe"
    exe.write_bytes(b"x")
    workdir = tmp_path / "stockdb"
    workdir.mkdir()
    calls = []

    def popen(*args, **popen_kwargs):
        calls.append((args, popen_kwargs))
        return process or FakeProcess()

    manager = FreeStockDBProcessManager(
        executable=exe,
        workdir=workdir,
        provider=provider,
        log_dir=tmp_path / "logs",
        start_timeout_seconds=kwargs.pop("start_timeout_seconds", 2),
        poll_interval_seconds=kwargs.pop("poll_interval_seconds", 0.01),
        popen_factory=popen,
        sleep_func=lambda _: None,
        monotonic_func=kwargs.pop("monotonic_func", Clock()),
        **kwargs,
    )
    return manager, calls


def test_already_healthy_does_not_start(tmp_path):
    manager, calls = make_manager(tmp_path, FakeProvider([True]))
    result = manager.ensure_running()
    assert result.status == "already_running"
    assert result.started_by_runner is False
    assert calls == []


def test_missing_executable_returns_failed(tmp_path):
    provider = FakeProvider([False])
    manager = FreeStockDBProcessManager(
        executable=tmp_path / "missing.exe",
        workdir=tmp_path,
        provider=provider,
        log_dir=tmp_path / "logs",
    )
    result = manager.ensure_running()
    assert result.status == "failed"
    assert "executable" in result.message


def test_missing_workdir_returns_failed(tmp_path):
    exe = tmp_path / "stockdb.exe"
    exe.write_bytes(b"x")
    manager = FreeStockDBProcessManager(
        executable=exe,
        workdir=tmp_path / "missing",
        provider=FakeProvider([False]),
        log_dir=tmp_path / "logs",
    )
    result = manager.ensure_running()
    assert result.status == "failed"
    assert "workdir" in result.message


def test_start_success_uses_safe_popen_options(tmp_path):
    process = FakeProcess(pid=456)
    manager, calls = make_manager(
        tmp_path, FakeProvider([False, True]), process=process
    )
    result = manager.ensure_running()
    assert result.status == "started"
    assert result.pid == 456
    args, kwargs = calls[0]
    assert args[0][0].endswith("stockdb.exe")
    assert kwargs["cwd"].endswith("stockdb")
    assert kwargs["shell"] is False
    assert kwargs["stdout"].name.endswith(".stdout.log")
    assert kwargs["stderr"].name.endswith(".stderr.log")


def test_process_early_exit_is_failed(tmp_path):
    process = FakeProcess(polls=[9])
    manager, _ = make_manager(
        tmp_path, FakeProvider([False]), process=process
    )
    result = manager.ensure_running()
    assert result.status == "failed"
    assert "returncode=9" in result.message


def test_start_timeout_terminates_process(tmp_path):
    process = FakeProcess()
    manager, _ = make_manager(
        tmp_path,
        FakeProvider([False, False, False]),
        process=process,
        start_timeout_seconds=0.05,
        monotonic_func=Clock(step=0.1),
    )
    result = manager.ensure_running()
    assert result.status == "failed"
    assert process.terminated is True


def test_stop_does_not_terminate_existing_service(tmp_path):
    process = FakeProcess()
    manager, _ = make_manager(tmp_path, FakeProvider([True]), process=process)
    result = manager.stop(process=process, started_by_runner=False)
    assert result.status == "not_running"
    assert process.terminated is False


def test_stop_terminates_runner_process(tmp_path):
    process = FakeProcess()
    manager, _ = make_manager(tmp_path, FakeProvider([False]), process=process)
    result = manager.stop(process=process, started_by_runner=True)
    assert result.status == "stopped"
    assert process.terminated is True


def test_stop_kills_after_terminate_timeout(tmp_path):
    process = FakeProcess(wait_timeout=True)
    manager, _ = make_manager(tmp_path, FakeProvider([False]), process=process)
    manager.stop(process=process, started_by_runner=True)
    assert process.terminated is True
    assert process.killed is True
