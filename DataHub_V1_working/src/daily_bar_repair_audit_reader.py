from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


class DailyBarRepairAuditError(ValueError):
    """Base error for reading repair audit reports."""


class DailyBarRepairAuditNotFoundError(DailyBarRepairAuditError):
    pass


class DailyBarRepairAuditInvalidError(DailyBarRepairAuditError):
    pass


def _path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _looks_like_repair_report(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    keys = {str(key).lower() for key in payload}
    if any("repair" in key for key in keys):
        return True
    if {"before", "after"}.issubset(keys):
        return True
    if "symbol" in keys and any(
        key in keys for key in ("ok", "status", "issues", "repaired_rows")
    ):
        return True
    if any(key in keys for key in ("succeeded", "failed", "results")):
        return True
    return False


def validate_repair_audit_report(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise DailyBarRepairAuditInvalidError("repair audit report must be a JSON object")
    if not _looks_like_repair_report(payload):
        raise DailyBarRepairAuditInvalidError(
            "JSON object does not look like a Daily Bars repair audit report"
        )
    return payload


def load_repair_audit_report(
    path: str | Path, *, validate: bool = True
) -> dict[str, Any]:
    report_path = _path(path)
    if not report_path.exists() or not report_path.is_file():
        raise DailyBarRepairAuditNotFoundError(
            f"repair audit report not found: {report_path}"
        )
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DailyBarRepairAuditInvalidError(
            f"failed to read repair audit report {report_path}: {exc}"
        ) from exc
    if validate:
        validate_repair_audit_report(payload)
    result = dict(payload)
    result.setdefault("report_path", str(report_path))
    return result


def _candidate_json_files(report_dir: str | Path) -> list[Path]:
    directory = _path(report_dir)
    if not directory.exists() or not directory.is_dir():
        raise DailyBarRepairAuditNotFoundError(
            f"repair audit report directory not found: {directory}"
        )
    return sorted(
        directory.rglob("*.json"),
        key=lambda item: (item.stat().st_mtime, item.name),
        reverse=True,
    )


def list_repair_audit_reports(
    report_dir: str | Path,
    *,
    limit: int | None = None,
    include_invalid: bool = False,
) -> dict[str, Any]:
    if limit is not None and int(limit) < 0:
        raise DailyBarRepairAuditError("limit cannot be negative")
    records: list[dict[str, Any]] = []
    for file_path in _candidate_json_files(report_dir):
        record: dict[str, Any] = {
            "path": str(file_path),
            "name": file_path.name,
            "size_bytes": file_path.stat().st_size,
            "modified_at": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat(),
        }
        try:
            payload = load_repair_audit_report(file_path, validate=True)
            record.update(
                {
                    "valid": True,
                    "ok": _extract_ok(payload),
                    "symbol": payload.get("symbol"),
                    "status": payload.get("status"),
                }
            )
        except DailyBarRepairAuditError as exc:
            if not include_invalid:
                continue
            record.update({"valid": False, "error": str(exc), "ok": False})
        records.append(record)
        if limit is not None and len(records) >= int(limit):
            break
    return {
        "ok": True,
        "report_dir": str(_path(report_dir)),
        "count": len(records),
        "reports": records,
    }


def get_latest_repair_audit_report_path(report_dir: str | Path) -> str:
    listing = list_repair_audit_reports(report_dir, limit=1, include_invalid=False)
    if not listing["reports"]:
        raise DailyBarRepairAuditNotFoundError(
            f"no valid repair audit reports found in: {_path(report_dir)}"
        )
    return str(listing["reports"][0]["path"])


def load_latest_repair_audit_report(report_dir: str | Path) -> dict[str, Any]:
    return load_repair_audit_report(
        get_latest_repair_audit_report_path(report_dir), validate=True
    )


def _extract_ok(payload: dict[str, Any]) -> bool | None:
    if "ok" in payload:
        return bool(payload["ok"])
    status = str(payload.get("status", "")).strip().lower()
    if status in {"ok", "pass", "passed", "success", "succeeded", "completed"}:
        return True
    if status in {"fail", "failed", "error", "partial_failure"}:
        return False
    if isinstance(payload.get("failed"), list):
        return len(payload["failed"]) == 0
    return None


def _count_from(payload: dict[str, Any], keys: Iterable[str]) -> int:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return len(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value)
    return 0


def summarize_repair_audit_reports(
    report_dir: str | Path, *, limit: int | None = None
) -> dict[str, Any]:
    listing = list_repair_audit_reports(
        report_dir, limit=limit, include_invalid=False
    )
    loaded: list[dict[str, Any]] = []
    for item in listing["reports"]:
        loaded.append(load_repair_audit_report(item["path"], validate=True))

    passed = 0
    failed = 0
    unknown = 0
    total_repaired_rows = 0
    total_succeeded = 0
    total_failed_items = 0
    symbols: set[str] = set()
    summaries: list[dict[str, Any]] = []

    for payload in loaded:
        ok = _extract_ok(payload)
        if ok is True:
            passed += 1
        elif ok is False:
            failed += 1
        else:
            unknown += 1
        symbol = payload.get("symbol")
        if symbol:
            symbols.add(str(symbol))
        repaired_rows = _count_from(
            payload, ("repaired_rows", "updated_rows", "rows_repaired")
        )
        succeeded_count = _count_from(
            payload, ("succeeded_count", "success_count", "passed_count", "succeeded")
        )
        failed_count = _count_from(
            payload, ("failed_count", "failure_count", "failed")
        )
        total_repaired_rows += repaired_rows
        total_succeeded += succeeded_count
        total_failed_items += failed_count
        summaries.append(
            {
                "report_path": payload.get("report_path"),
                "ok": ok,
                "status": payload.get("status"),
                "symbol": symbol,
                "repaired_rows": repaired_rows,
                "succeeded_count": succeeded_count,
                "failed_count": failed_count,
            }
        )

    return {
        "ok": failed == 0,
        "report_dir": listing["report_dir"],
        "report_count": len(loaded),
        "passed_report_count": passed,
        "failed_report_count": failed,
        "unknown_report_count": unknown,
        "symbol_count": len(symbols),
        "symbols": sorted(symbols),
        "total_repaired_rows": total_repaired_rows,
        "total_succeeded_count": total_succeeded,
        "total_failed_count": total_failed_items,
        "latest_report_path": summaries[0]["report_path"] if summaries else None,
        "reports": summaries,
    }
