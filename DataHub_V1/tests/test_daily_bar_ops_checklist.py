from __future__ import annotations

import json
from pathlib import Path

from src.daily_bar_ops_checklist import (
    DailyBarCapability,
    check_one_capability,
    render_daily_bar_ops_markdown,
    run_and_write_daily_bar_final_checkpoint,
    run_daily_bar_final_checkpoint,
    write_json_report,
    write_markdown_report,
)


def test_check_one_capability_passes_for_builtin_module() -> None:
    capability = DailyBarCapability(
        key="json_builtin",
        group="test",
        module="json",
        attributes=("loads", "dumps"),
        description="json module should provide loads and dumps",
        required=True,
    )

    result = check_one_capability(capability)

    assert result.ok is True
    assert result.missing_attributes == []
    assert result.error is None


def test_check_one_capability_detects_missing_attribute() -> None:
    capability = DailyBarCapability(
        key="json_missing",
        group="test",
        module="json",
        attributes=("not_exists_12345",),
        description="missing attribute should fail",
        required=True,
    )

    result = check_one_capability(capability)

    assert result.ok is False
    assert result.missing_attributes == ["not_exists_12345"]


def test_run_daily_bar_final_checkpoint_custom_capabilities() -> None:
    capabilities = (
        DailyBarCapability(
            key="json_builtin",
            group="test",
            module="json",
            attributes=("loads", "dumps"),
            description="json module should pass",
            required=True,
        ),
    )

    report = run_daily_bar_final_checkpoint(capabilities)

    assert report["ok"] is True
    assert report["required_count"] == 1
    assert report["required_passed"] == 1
    assert report["required_failed"] == 0
    assert report["capabilities"][0]["key"] == "json_builtin"


def test_run_daily_bar_final_checkpoint_fails_required_missing() -> None:
    capabilities = (
        DailyBarCapability(
            key="json_missing",
            group="test",
            module="json",
            attributes=("not_exists_12345",),
            description="missing attribute should fail",
            required=True,
        ),
    )

    report = run_daily_bar_final_checkpoint(capabilities)

    assert report["ok"] is False
    assert report["required_count"] == 1
    assert report["required_failed"] == 1


def test_render_daily_bar_ops_markdown_contains_commands() -> None:
    capabilities = (
        DailyBarCapability(
            key="json_builtin",
            group="test",
            module="json",
            attributes=("loads", "dumps"),
            description="json module should pass",
            required=True,
        ),
    )

    report = run_daily_bar_final_checkpoint(capabilities)
    markdown = render_daily_bar_ops_markdown(report)

    assert "# Daily Bars 数据层最终运维说明" in markdown
    assert "Daily Bars 最终 checkpoint：PASS" in markdown
    assert "日常运维命令" in markdown
    assert "batch-update-daily-bars" in markdown
    assert "summarize-repair-reports" in markdown


def test_write_json_report(tmp_path: Path) -> None:
    path = tmp_path / "reports" / "checkpoint.json"
    output = write_json_report({"ok": True}, path)

    loaded = json.loads(Path(output).read_text(encoding="utf-8"))

    assert loaded["ok"] is True


def test_write_markdown_report(tmp_path: Path) -> None:
    path = tmp_path / "reports" / "guide.md"
    output = write_markdown_report("# hello", path)

    assert Path(output).read_text(encoding="utf-8") == "# hello"


def test_run_and_write_daily_bar_final_checkpoint(tmp_path: Path) -> None:
    json_path = tmp_path / "checkpoint.json"
    md_path = tmp_path / "ops.md"

    report = run_and_write_daily_bar_final_checkpoint(
        report_json=json_path,
        report_md=md_path,
    )

    assert "ok" in report
    assert json_path.exists()
    assert md_path.exists()
    assert "Daily Bars 数据层最终运维说明" in md_path.read_text(encoding="utf-8")
