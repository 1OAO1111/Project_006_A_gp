from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import requests


ALLOWED_SEVERITIES = frozenset({"info", "warning", "error", "critical"})
ALLOWED_EVENT_TYPES = frozenset(
    {
        "run_success",
        "partial_failure",
        "provider_failed",
        "trading_day_unknown",
        "data_not_ready",
        "task_failed",
        "recovered",
    }
)
_FAILURE_STATUSES = frozenset(
    {
        "partial_failure",
        "provider_failed",
        "trading_day_unknown",
        "data_not_ready",
        "task_failed",
    }
)
_STATUS_MAPPING = {
    "partial_failure": ("warning", "partial_failure"),
    "provider_failed": ("critical", "provider_failed"),
    "trading_day_unknown": ("warning", "trading_day_unknown"),
    "data_not_ready": ("warning", "data_not_ready"),
    "task_failed": ("critical", "task_failed"),
}
_URL_RE = re.compile(r"https?://[^\s\"']+", re.IGNORECASE)


class ArchiveAlertSinkError(RuntimeError):
    """Raised when an alert sink cannot deliver an event."""


@dataclass(frozen=True)
class ArchiveAlertEvent:
    event_id: str
    created_at: str
    trade_date: str
    severity: str
    event_type: str
    status: str
    exit_code: int
    title: str
    message: str
    summary_path: str | None
    error_type: str | None
    error_message: str | None
    archive_summary: dict | None

    def __post_init__(self) -> None:
        if self.severity not in ALLOWED_SEVERITIES:
            raise ValueError(f"Invalid alert severity: {self.severity}")
        if self.event_type not in ALLOWED_EVENT_TYPES:
            raise ValueError(f"Invalid alert event type: {self.event_type}")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _object_to_dict(value: Any) -> dict | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return dict(value)
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "__dict__"):
        return dict(vars(value))
    return None


def _result_value(result: Any, name: str, default: Any = None) -> Any:
    if isinstance(result, dict):
        return result.get(name, default)
    return getattr(result, name, default)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _failed_count(archive_summary: dict | None) -> int:
    if not archive_summary:
        return 0
    return max(0, _safe_int(archive_summary.get("failed"), 0))


def _make_event(
    *,
    trade_date: str,
    severity: str,
    event_type: str,
    status: str,
    exit_code: int,
    title: str,
    message: str,
    summary_path: str | None,
    error_type: str | None,
    error_message: str | None,
    archive_summary: dict | None,
) -> ArchiveAlertEvent:
    return ArchiveAlertEvent(
        event_id=uuid.uuid4().hex,
        created_at=_utc_now_iso(),
        trade_date=trade_date,
        severity=severity,
        event_type=event_type,
        status=status,
        exit_code=exit_code,
        title=title,
        message=message,
        summary_path=summary_path,
        error_type=error_type,
        error_message=error_message[:2000] if error_message else None,
        archive_summary=archive_summary,
    )


def build_alert_event(
    run_result: Any,
    *,
    alert_on_success: bool | None = None,
) -> ArchiveAlertEvent | None:
    """Convert a daily archive result into one alert event, if required."""
    if alert_on_success is None:
        try:
            from src.config import DAILY_ARCHIVE_ALERT_ON_SUCCESS

            alert_on_success = bool(DAILY_ARCHIVE_ALERT_ON_SUCCESS)
        except Exception:
            alert_on_success = False

    trade_date = str(_result_value(run_result, "trade_date", "") or "")
    status = str(_result_value(run_result, "status", "") or "")
    exit_code = _safe_int(_result_value(run_result, "exit_code", 0), 0)
    summary_path_raw = _result_value(run_result, "summary_path")
    summary_path = str(summary_path_raw) if summary_path_raw else None
    error_type_raw = _result_value(run_result, "error_type")
    error_type = str(error_type_raw) if error_type_raw else None
    error_message_raw = _result_value(run_result, "error_message")
    error_message = str(error_message_raw)[:2000] if error_message_raw else None
    archive_summary = _object_to_dict(_result_value(run_result, "archive_summary"))
    failed = _failed_count(archive_summary)

    if status == "skipped_non_trading_day":
        return None
    if status == "success":
        if not alert_on_success:
            return None
        severity, event_type = "info", "run_success"
    elif status in _STATUS_MAPPING:
        severity, event_type = _STATUS_MAPPING[status]
    elif exit_code != 0:
        severity, event_type = "error", "task_failed"
    else:
        return None

    title = f"DataHub archive {status}: {trade_date}"
    details = [
        f"trade_date={trade_date}",
        f"status={status}",
        f"exit_code={exit_code}",
    ]
    if archive_summary is not None:
        details.append(f"failed={failed}")
    if error_type:
        details.append(f"error_type={error_type}")
    if error_message:
        details.append(f"error={error_message[:300]}")

    return _make_event(
        trade_date=trade_date,
        severity=severity,
        event_type=event_type,
        status=status,
        exit_code=exit_code,
        title=title,
        message="; ".join(details),
        summary_path=summary_path,
        error_type=error_type,
        error_message=error_message,
        archive_summary=archive_summary,
    )


def _append_jsonl(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(encoded)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8", newline="") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass


class JsonlAlertSink:
    def __init__(self, alert_dir: str | Path) -> None:
        self.alert_dir = Path(alert_dir).expanduser()

    def send(self, event: ArchiveAlertEvent) -> None:
        payload = asdict(event)
        try:
            _append_jsonl(self.alert_dir / "alerts.jsonl", payload)
            month = event.created_at[:7]
            _append_jsonl(self.alert_dir / f"{month}.jsonl", payload)
        except Exception as exc:
            raise ArchiveAlertSinkError(
                f"Local JSONL alert write failed: {type(exc).__name__}: {exc}"
            ) from exc


class WebhookAlertSink:
    def __init__(
        self,
        *,
        url: str,
        timeout_seconds: float = 5.0,
        session: requests.Session | Any | None = None,
    ) -> None:
        if not str(url).strip():
            raise ValueError("Webhook URL must not be empty.")
        if float(timeout_seconds) <= 0:
            raise ValueError("timeout_seconds must be > 0.")
        self._url = str(url).strip()
        self.timeout_seconds = float(timeout_seconds)
        self.session = session or requests.Session()

    def send(self, event: ArchiveAlertEvent) -> None:
        try:
            payload = asdict(event)
            payload.pop("summary_path", None)
            response = self.session.post(
                self._url,
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
        except Exception as exc:
            safe_message = _URL_RE.sub("<redacted-url>", str(exc))[:1000]
            raise ArchiveAlertSinkError(
                f"Webhook delivery failed: {type(exc).__name__}: {safe_message}"
            ) from exc


class ArchiveAlertService:
    def __init__(
        self,
        *,
        sinks: Iterable[Any],
        state_dir: str | Path,
        alert_on_success: bool | None = None,
    ) -> None:
        self.sinks = tuple(sinks)
        self.alert_dir = Path(state_dir).expanduser()
        self.alert_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.alert_dir / "alert_state.json"
        self.notifier_errors_path = self.alert_dir / "notifier_errors.jsonl"
        self.alert_on_success = alert_on_success

    def _read_state(self) -> dict:
        if not self.state_path.exists():
            return {}
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("alert state must be a JSON object")
            return payload
        except Exception as exc:
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.alert_dir / f"alert_state.corrupt.{timestamp}.json"
            try:
                os.replace(self.state_path, backup)
            except OSError:
                pass
            self._record_notifier_error(
                sink_name="ArchiveAlertState",
                event_id=None,
                exc=exc,
            )
            return {}

    def _write_state(self, state: dict) -> None:
        try:
            _write_json_atomic(self.state_path, state)
        except Exception as exc:
            self._record_notifier_error(
                sink_name="ArchiveAlertState",
                event_id=None,
                exc=exc,
            )

    def _record_notifier_error(
        self,
        *,
        sink_name: str,
        event_id: str | None,
        exc: Exception,
    ) -> None:
        message = _URL_RE.sub("<redacted-url>", str(exc))[:1000]
        payload = {
            "created_at": _utc_now_iso(),
            "sink": sink_name,
            "event_id": event_id,
            "error_type": type(exc).__name__,
            "error_message": message,
        }
        try:
            _append_jsonl(self.notifier_errors_path, payload)
        except Exception:
            # Monitoring errors must never escape into the archive workflow.
            pass

    def _recovered_event(self, run_result: Any, state: dict) -> ArchiveAlertEvent:
        trade_date = str(_result_value(run_result, "trade_date", "") or "")
        previous_status = str(state.get("last_run_status") or "unknown")
        previous_trade_date = str(state.get("last_run_trade_date") or "unknown")
        summary_path_raw = _result_value(run_result, "summary_path")
        return _make_event(
            trade_date=trade_date,
            severity="info",
            event_type="recovered",
            status="recovered",
            exit_code=0,
            title=f"DataHub archive recovered: {trade_date}",
            message=(
                f"trade_date={trade_date}; status=recovered; exit_code=0; "
                f"previous_status={previous_status}; "
                f"previous_trade_date={previous_trade_date}"
            ),
            summary_path=str(summary_path_raw) if summary_path_raw else None,
            error_type=None,
            error_message=None,
            archive_summary=_object_to_dict(
                _result_value(run_result, "archive_summary")
            ),
        )

    def _send_event(self, event: ArchiveAlertEvent) -> list[dict]:
        results: list[dict] = []
        for sink in self.sinks:
            sink_name = type(sink).__name__
            try:
                sink.send(event)
                results.append(
                    {
                        "sink": sink_name,
                        "status": "success",
                        "event_id": event.event_id,
                        "event_type": event.event_type,
                    }
                )
            except Exception as exc:
                self._record_notifier_error(
                    sink_name=sink_name,
                    event_id=event.event_id,
                    exc=exc,
                )
                results.append(
                    {
                        "sink": sink_name,
                        "status": "failed",
                        "event_id": event.event_id,
                        "event_type": event.event_type,
                        "error_type": type(exc).__name__,
                        "error_message": _URL_RE.sub(
                            "<redacted-url>", str(exc)
                        )[:500],
                    }
                )
        return results

    def process_run_result(self, run_result: Any) -> list[dict]:
        status = str(_result_value(run_result, "status", "") or "")
        if status == "skipped_non_trading_day":
            return []

        state = self._read_state()
        previous_status = str(state.get("last_run_status") or "")
        is_success = status == "success"
        previous_failed = bool(previous_status) and previous_status not in {
            "success",
            "skipped_non_trading_day",
        }

        if is_success and previous_failed:
            event = self._recovered_event(run_result, state)
        else:
            event = build_alert_event(
                run_result,
                alert_on_success=self.alert_on_success,
            )

        sink_results = self._send_event(event) if event is not None else []

        now = _utc_now_iso()
        new_state = {
            "last_run_status": status,
            "last_run_exit_code": _safe_int(
                _result_value(run_result, "exit_code", 0), 0
            ),
            "last_run_trade_date": str(
                _result_value(run_result, "trade_date", "") or ""
            ),
            "last_failure_event_id": state.get("last_failure_event_id"),
            "updated_at": now,
        }
        if status != "success":
            new_state["last_failure_event_id"] = (
                event.event_id if event is not None else state.get("last_failure_event_id")
            )
        self._write_state(new_state)
        return sink_results
