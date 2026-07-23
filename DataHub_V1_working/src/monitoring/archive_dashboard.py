from __future__ import annotations

import html
import json
import os
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


_SUCCESS_STATUS = "success"
_SKIPPED_STATUS = "skipped_non_trading_day"
_WARNING_STATUSES = {
    "partial_failure",
    "data_not_ready",
    "trading_day_unknown",
}
_CRITICAL_STATUSES = {"provider_failed", "task_failed"}


@dataclass(frozen=True)
class DashboardBuildResult:
    output_path: str
    generated_at: str
    run_count: int
    success_count: int
    failure_count: int
    latest_status: str | None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _append_jsonl(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass


def _write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(temp, path)
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass


def _write_json_atomic(path: Path, payload: dict) -> None:
    _write_text_atomic(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _parse_trade_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _parse_started_at(value: Any, trade_date: str) -> datetime:
    if value:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    parsed_date = _parse_trade_date(trade_date) or date.min
    return datetime.combine(parsed_date, datetime.min.time(), tzinfo=timezone.utc)


def _as_dict(value: Any) -> dict:
    return dict(value) if isinstance(value, dict) else {}


def _normalize_run(payload: dict, directory_date: str) -> dict:
    archive = _as_dict(payload.get("archive_summary"))
    provider = _as_dict(payload.get("provider"))
    trading = _as_dict(payload.get("trading_day"))
    readiness = _as_dict(payload.get("readiness"))

    def first(*values: Any) -> Any:
        for value in values:
            if value is not None:
                return value
        return None

    run = {
        "trade_date": str(payload.get("trade_date") or directory_date),
        "status": str(payload.get("status") or ""),
        "exit_code": first(payload.get("exit_code"), ""),
        "started_at": str(payload.get("started_at") or ""),
        "finished_at": str(payload.get("finished_at") or ""),
        "duration_ms": first(payload.get("duration_ms"), ""),
        "provider_status": str(
            first(payload.get("provider_status"), provider.get("status"), "")
        ),
        "trading_day_status": str(
            first(payload.get("trading_day_status"), trading.get("status"), "")
        ),
        "readiness_status": str(
            first(payload.get("readiness_status"), readiness.get("status"), "")
        ),
        "total": first(archive.get("total"), ""),
        "success": first(archive.get("success"), ""),
        "empty": first(archive.get("empty"), ""),
        "failed": first(archive.get("failed"), ""),
        "skipped": first(archive.get("skipped"), ""),
        "error_type": str(payload.get("error_type") or ""),
        "error_message": str(payload.get("error_message") or ""),
        "summary_path": str(payload.get("summary_path") or ""),
    }
    run["_sort_started_at"] = _parse_started_at(
        run["started_at"], run["trade_date"]
    )
    return run


def _public_run(run: dict) -> dict:
    return {key: value for key, value in run.items() if not key.startswith("_")}


def _status_class(status: str) -> str:
    if status == _SUCCESS_STATUS:
        return "status-success"
    if status == _SKIPPED_STATUS:
        return "status-skipped"
    if status in _WARNING_STATUSES:
        return "status-warning"
    if status in _CRITICAL_STATUSES:
        return "status-critical"
    return "status-unknown"


def _display(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return html.escape(str(value), quote=True)


class ArchiveDashboardBuilder:
    def __init__(
        self,
        *,
        archive_state_dir: str | Path,
        dashboard_dir: str | Path,
        recent_days: int = 30,
    ) -> None:
        if int(recent_days) <= 0:
            raise ValueError("recent_days must be > 0.")
        self.archive_state_dir = Path(archive_state_dir).expanduser()
        self.dashboard_dir = Path(dashboard_dir).expanduser()
        self.recent_days = int(recent_days)
        self.errors_path = self.dashboard_dir / "dashboard_build_errors.jsonl"

    def _record_error(self, path: Path, exc: Exception) -> None:
        try:
            _append_jsonl(
                self.errors_path,
                {
                    "created_at": _utc_now().isoformat(),
                    "path": str(path),
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:1000],
                },
            )
        except Exception:
            pass

    def _read_json(self, path: Path) -> dict | None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("run summary must be a JSON object")
            return payload
        except Exception as exc:
            self._record_error(path, exc)
            return None

    def _fallback_run(self, date_dir: Path) -> dict | None:
        runs_dir = date_dir / "runs"
        if not runs_dir.is_dir():
            return None
        candidates: list[tuple[datetime, Path, dict]] = []
        for path in runs_dir.glob("*.json"):
            payload = self._read_json(path)
            if payload is None:
                continue
            normalized = _normalize_run(payload, date_dir.name)
            candidates.append((normalized["_sort_started_at"], path, payload))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1].name), reverse=True)
        return candidates[0][2]

    def _collect_runs(self) -> list[dict]:
        if not self.archive_state_dir.exists():
            return []
        today = _utc_now().date()
        cutoff = today - timedelta(days=self.recent_days - 1)
        runs: list[dict] = []
        for date_dir in self.archive_state_dir.iterdir():
            if not date_dir.is_dir():
                continue
            parsed_date = _parse_trade_date(date_dir.name)
            if parsed_date is None or parsed_date < cutoff or parsed_date > today:
                continue
            summary_path = date_dir / "run_summary.json"
            if summary_path.exists():
                payload = self._read_json(summary_path)
                if payload is None:
                    continue
            else:
                payload = self._fallback_run(date_dir)
                if payload is None:
                    continue
            run = _normalize_run(payload, date_dir.name)
            run["summary_path"] = str(summary_path)
            runs.append(run)
        runs.sort(key=lambda item: item["_sort_started_at"], reverse=True)
        return runs

    def _build_data(self, runs: list[dict], generated_at: str) -> dict:
        public_runs = [_public_run(run) for run in runs]
        success_runs = [run for run in runs if run["status"] == _SUCCESS_STATUS]
        failure_runs = [
            run
            for run in runs
            if run["status"] not in {_SUCCESS_STATUS, _SKIPPED_STATUS}
        ]
        eligible_count = len(success_runs) + len(failure_runs)
        success_rate = (
            round((len(success_runs) / eligible_count) * 100, 2)
            if eligible_count
            else 0.0
        )
        latest = runs[0] if runs else None
        latest_success = success_runs[0] if success_runs else None
        latest_failure = failure_runs[0] if failure_runs else None
        return {
            "generated_at": generated_at,
            "recent_days": self.recent_days,
            "run_count": len(runs),
            "success_count": len(success_runs),
            "failure_count": len(failure_runs),
            "success_rate": success_rate,
            "latest_status": latest["status"] if latest else None,
            "latest_trade_date": latest["trade_date"] if latest else None,
            "latest_exit_code": latest["exit_code"] if latest else None,
            "latest_duration_ms": latest["duration_ms"] if latest else None,
            "latest_success_date": (
                latest_success["trade_date"] if latest_success else None
            ),
            "latest_failure_date": (
                latest_failure["trade_date"] if latest_failure else None
            ),
            "runs": public_runs,
            "recent_failures": [
                _public_run(run) for run in failure_runs[:10]
            ],
        }

    def _render_cards(self, data: dict) -> str:
        cards = [
            ("最近任务状态", data["latest_status"]),
            ("最近交易日期", data["latest_trade_date"]),
            ("最近退出码", data["latest_exit_code"]),
            ("最近任务耗时", (
                f"{data['latest_duration_ms']} ms"
                if data["latest_duration_ms"] not in (None, "")
                else None
            )),
            ("最近成功日期", data["latest_success_date"]),
            ("最近失败日期", data["latest_failure_date"]),
            (f"最近 {self.recent_days} 天成功率", f"{data['success_rate']:.2f}%"),
        ]
        return "".join(
            '<section class="card"><div class="card-label">'
            + _display(label)
            + '</div><div class="card-value">'
            + _display(value)
            + "</div></section>"
            for label, value in cards
        )

    def _render_runs_table(self, runs: list[dict]) -> str:
        headers = [
            ("trade_date", "trade_date"),
            ("status", "status"),
            ("exit_code", "exit_code"),
            ("started_at", "started_at"),
            ("duration_ms", "duration_ms"),
            ("provider", "provider_status"),
            ("trading_day", "trading_day_status"),
            ("readiness", "readiness_status"),
            ("total", "total"),
            ("success", "success"),
            ("empty", "empty"),
            ("failed", "failed"),
            ("skipped", "skipped"),
            ("error_type", "error_type"),
            ("error_message", "error_message"),
        ]
        thead = "".join(f"<th>{_display(label)}</th>" for label, _ in headers)
        rows: list[str] = []
        for run in runs:
            cells: list[str] = []
            for _, key in headers:
                value = run.get(key)
                if key == "status":
                    cells.append(
                        f'<td><span class="status {_status_class(str(value))}">'
                        f"{_display(value)}</span></td>"
                    )
                elif key == "error_message":
                    cells.append(f'<td class="error-cell">{_display(value)}</td>')
                else:
                    cells.append(f"<td>{_display(value)}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        return (
            '<div class="table-wrap"><table><thead><tr>'
            + thead
            + "</tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table></div>"
        )

    def _render_failures(self, failures: list[dict]) -> str:
        if not failures:
            return '<p class="empty">最近没有非成功任务。</p>'
        blocks = []
        for run in failures:
            error_message = str(run.get("error_message") or "")[:300]
            blocks.append(
                '<article class="failure">'
                '<div class="failure-title">'
                f'<span class="status {_status_class(str(run.get("status", "")))}">'
                f'{_display(run.get("status"))}</span> '
                f'{_display(run.get("trade_date"))} · exit={_display(run.get("exit_code"))}'
                "</div>"
                f'<div><strong>类型：</strong>{_display(run.get("error_type"))}</div>'
                f'<div><strong>信息：</strong>{_display(error_message)}</div>'
                "</article>"
            )
        return "".join(blocks)

    def _render_html(self, data: dict) -> str:
        if data["runs"]:
            content = (
                "<h2>最近运行</h2>"
                + self._render_runs_table(data["runs"])
                + "<h2>最近 10 次非成功任务</h2>"
                + self._render_failures(data["recent_failures"])
            )
        else:
            content = '<p class="empty large">暂无归档运行记录</p>'
        return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DataHub Daily Minute Archive Dashboard</title>
<style>
:root {{ color-scheme: light; font-family: Inter, "Segoe UI", Arial, sans-serif; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #f4f6f8; color: #18212b; }}
main {{ max-width: 1680px; margin: 0 auto; padding: 28px; }}
h1 {{ margin: 0 0 8px; font-size: 28px; }}
h2 {{ margin: 30px 0 12px; font-size: 20px; }}
.meta {{ color: #66717d; margin-bottom: 20px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }}
.card {{ background: white; border: 1px solid #dfe4e8; border-radius: 10px; padding: 16px; box-shadow: 0 2px 8px rgba(0,0,0,.04); }}
.card-label {{ color: #66717d; font-size: 13px; }}
.card-value {{ margin-top: 8px; font-size: 21px; font-weight: 650; overflow-wrap: anywhere; }}
.table-wrap {{ overflow-x: auto; background: white; border: 1px solid #dfe4e8; border-radius: 10px; }}
table {{ width: 100%; border-collapse: collapse; white-space: nowrap; }}
th, td {{ padding: 10px 12px; border-bottom: 1px solid #edf0f2; text-align: left; font-size: 13px; vertical-align: top; }}
th {{ background: #f8fafb; position: sticky; top: 0; z-index: 1; }}
.error-cell {{ white-space: normal; min-width: 220px; max-width: 420px; overflow-wrap: anywhere; }}
.status {{ display: inline-block; border-radius: 999px; padding: 3px 8px; font-weight: 650; }}
.status-success {{ background: #dcfce7; color: #166534; }}
.status-skipped {{ background: #e5e7eb; color: #4b5563; }}
.status-warning {{ background: #fef3c7; color: #92400e; }}
.status-critical {{ background: #fee2e2; color: #991b1b; }}
.status-unknown {{ background: #e0e7ff; color: #3730a3; }}
.failure {{ background: white; border-left: 5px solid #dc2626; border-radius: 8px; padding: 14px 16px; margin: 10px 0; box-shadow: 0 2px 8px rgba(0,0,0,.04); overflow-wrap: anywhere; }}
.failure-title {{ font-weight: 650; margin-bottom: 8px; }}
.empty {{ color: #66717d; }}
.empty.large {{ background: white; border: 1px dashed #b9c1c9; border-radius: 10px; padding: 36px; text-align: center; font-size: 18px; }}
</style>
</head>
<body>
<main>
<h1>DataHub Daily Minute Archive Dashboard</h1>
<div class="meta">生成时间：{_display(data['generated_at'])} · 展示最近 {self.recent_days} 天</div>
<div class="cards">{self._render_cards(data)}</div>
{content}
</main>
</body>
</html>
"""

    def build(self) -> DashboardBuildResult:
        generated_at = _utc_now().isoformat()
        self.dashboard_dir.mkdir(parents=True, exist_ok=True)
        runs = self._collect_runs()
        data = self._build_data(runs, generated_at)
        data_path = self.dashboard_dir / "dashboard_data.json"
        output_path = self.dashboard_dir / "index.html"
        _write_json_atomic(data_path, data)
        _write_text_atomic(output_path, self._render_html(data))
        return DashboardBuildResult(
            output_path=str(output_path),
            generated_at=generated_at,
            run_count=data["run_count"],
            success_count=data["success_count"],
            failure_count=data["failure_count"],
            latest_status=data["latest_status"],
        )
