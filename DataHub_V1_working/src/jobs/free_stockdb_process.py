from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


class FreeStockDBProcessError(RuntimeError):
    """Raised when the local free-stockdb process cannot be managed safely."""


@dataclass(frozen=True)
class FreeStockDBProcessResult:
    status: str
    running: bool
    started_by_runner: bool
    pid: int | None
    message: str | None = None


class FreeStockDBProcessManager:
    """Start and stop only the free-stockdb process created by this runner."""

    def __init__(
        self,
        *,
        executable: str | Path,
        workdir: str | Path,
        provider: Any,
        log_dir: str | Path | None = None,
        start_timeout_seconds: float = 30.0,
        poll_interval_seconds: float = 1.0,
        stop_timeout_seconds: float = 5.0,
        popen_factory: Callable[..., Any] | None = None,
        sleep_func: Callable[[float], None] | None = None,
        monotonic_func: Callable[[], float] | None = None,
    ) -> None:
        if start_timeout_seconds <= 0:
            raise ValueError("start_timeout_seconds must be > 0.")
        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be > 0.")
        if stop_timeout_seconds <= 0:
            raise ValueError("stop_timeout_seconds must be > 0.")
        if not callable(getattr(provider, "check_health", None)):
            raise TypeError("provider must expose check_health().")

        self.executable = Path(executable).expanduser()
        self.workdir = Path(workdir).expanduser()
        self.provider = provider
        if log_dir is None:
            from src.config import DAILY_ARCHIVE_LOG_DIR
            self.log_dir = Path(DAILY_ARCHIVE_LOG_DIR)
        else:
            self.log_dir = Path(log_dir).expanduser()
        self.start_timeout_seconds = float(start_timeout_seconds)
        self.poll_interval_seconds = float(poll_interval_seconds)
        self.stop_timeout_seconds = float(stop_timeout_seconds)
        self._popen_factory = popen_factory or subprocess.Popen
        self._sleep = sleep_func or time.sleep
        self._monotonic = monotonic_func or time.monotonic
        self._managed_process: Any | None = None

    @property
    def managed_process(self) -> Any | None:
        return self._managed_process

    def _is_healthy(self) -> bool:
        try:
            return bool(self.provider.check_health())
        except Exception:
            return False

    def _validate_paths(self) -> None:
        if not self.executable.exists() or not self.executable.is_file():
            raise FreeStockDBProcessError(
                f"free-stockdb executable does not exist: {self.executable}"
            )
        if not self.workdir.exists() or not self.workdir.is_dir():
            raise FreeStockDBProcessError(
                f"free-stockdb workdir does not exist: {self.workdir}"
            )

    def _creationflags(self) -> int:
        return int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)) | int(
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

    def _log_paths(self) -> tuple[Path, Path]:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        directory = self.log_dir / "provider"
        directory.mkdir(parents=True, exist_ok=True)
        return (
            directory / f"free_stockdb_{timestamp}.stdout.log",
            directory / f"free_stockdb_{timestamp}.stderr.log",
        )

    def ensure_running(self) -> FreeStockDBProcessResult:
        if self._is_healthy():
            return FreeStockDBProcessResult(
                status="already_running",
                running=True,
                started_by_runner=False,
                pid=None,
                message=None,
            )

        try:
            self._validate_paths()
        except FreeStockDBProcessError as exc:
            return FreeStockDBProcessResult(
                status="failed",
                running=False,
                started_by_runner=False,
                pid=None,
                message=str(exc),
            )

        stdout_path, stderr_path = self._log_paths()
        process = None
        try:
            with stdout_path.open("ab") as stdout_file, stderr_path.open("ab") as stderr_file:
                process = self._popen_factory(
                    [str(self.executable)],
                    cwd=str(self.workdir),
                    shell=False,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    creationflags=self._creationflags(),
                )
        except Exception as exc:
            return FreeStockDBProcessResult(
                status="failed",
                running=False,
                started_by_runner=True,
                pid=getattr(process, "pid", None),
                message=f"Failed to start free-stockdb: {type(exc).__name__}: {exc}",
            )

        self._managed_process = process
        deadline = self._monotonic() + self.start_timeout_seconds

        while self._monotonic() < deadline:
            returncode = process.poll()
            if returncode is not None:
                self._managed_process = None
                return FreeStockDBProcessResult(
                    status="failed",
                    running=False,
                    started_by_runner=True,
                    pid=getattr(process, "pid", None),
                    message=f"free-stockdb exited before becoming healthy; returncode={returncode}",
                )

            if self._is_healthy():
                return FreeStockDBProcessResult(
                    status="started",
                    running=True,
                    started_by_runner=True,
                    pid=getattr(process, "pid", None),
                    message=(
                        f"stdout={stdout_path}; stderr={stderr_path}"
                    ),
                )

            self._sleep(self.poll_interval_seconds)

        self._stop_process(process)
        self._managed_process = None
        return FreeStockDBProcessResult(
            status="failed",
            running=False,
            started_by_runner=True,
            pid=getattr(process, "pid", None),
            message=(
                "Timed out waiting for free-stockdb health check "
                f"after {self.start_timeout_seconds:.1f}s."
            ),
        )

    def _stop_process(self, process: Any) -> None:
        try:
            process.terminate()
        except Exception:
            return

        try:
            process.wait(timeout=self.stop_timeout_seconds)
            return
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            return

        try:
            process.kill()
            process.wait(timeout=self.stop_timeout_seconds)
        except Exception:
            pass

    def stop(
        self,
        *,
        process: Any | None = None,
        started_by_runner: bool,
    ) -> FreeStockDBProcessResult:
        if not started_by_runner:
            return FreeStockDBProcessResult(
                status="not_running",
                running=self._is_healthy(),
                started_by_runner=False,
                pid=None,
                message="Existing service was not started by this runner and was not stopped.",
            )

        target = process or self._managed_process
        if target is None:
            return FreeStockDBProcessResult(
                status="not_running",
                running=False,
                started_by_runner=True,
                pid=None,
                message="No runner-managed process is available to stop.",
            )

        pid = getattr(target, "pid", None)
        self._stop_process(target)
        if target is self._managed_process:
            self._managed_process = None

        return FreeStockDBProcessResult(
            status="stopped",
            running=False,
            started_by_runner=True,
            pid=pid,
            message=None,
        )
