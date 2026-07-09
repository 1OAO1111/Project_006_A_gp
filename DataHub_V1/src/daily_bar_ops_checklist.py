from __future__ import annotations

import importlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence


class DailyBarOpsChecklistError(ValueError):
    """Daily Bars final ops checklist error."""


@dataclass(frozen=True)
class DailyBarCapability:
    key: str
    group: str
    module: str
    attributes: tuple[str, ...]
    description: str
    required: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DailyBarCapabilityCheckResult:
    key: str
    group: str
    module: str
    attributes: list[str]
    description: str
    required: bool
    ok: bool
    missing_attributes: list[str]
    error: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_DAILY_BAR_CAPABILITIES: tuple[DailyBarCapability, ...] = (
    DailyBarCapability(
        key="batch_update_workflow",
        group="production",
        module="src.daily_bar_batch_update",
        attributes=(
            "run_daily_bar_batch_update",
            "load_symbols_file",
            "write_daily_bar_batch_update_report",
            "make_datahub_daily_bar_update_func",
        ),
        description="全市场批量更新、失败隔离、重试、dry-run 与 JSON 报告",
        required=True,
    ),
    DailyBarCapability(
        key="adjustment_support",
        group="research",
        module="src.daily_bar_adjustment",
        attributes=(
            "build_daily_bar_adjustment_factors",
            "normalize_daily_bar_adjustment_factors",
            "apply_daily_bar_adjustment",
            "evaluate_daily_bar_adjustment_quality",
        ),
        description="前复权、后复权、复权因子推导与复权质量检查",
        required=True,
    ),
    DailyBarCapability(
        key="repair_audit_reader",
        group="ops",
        module="src.daily_bar_repair_audit_reader",
        attributes=(
            "list_repair_audit_reports",
            "load_repair_audit_report",
            "get_latest_repair_audit_report_path",
            "load_latest_repair_audit_report",
            "summarize_repair_audit_reports",
        ),
        description="修复审计报告读取、最近报告定位和历史报告汇总",
        required=True,
    ),
    DailyBarCapability(
        key="datahub_public_api",
        group="api",
        module="src.datahub",
        attributes=(
            "DataHub",
        ),
        description="DataHub 对外统一入口",
        required=True,
    ),
    DailyBarCapability(
        key="daily_bar_cli",
        group="cli",
        module="src.daily_bar_cli",
        attributes=(),
        description="Daily Bars 命令行入口",
        required=True,
    ),
)


DAILY_BAR_OPS_COMMANDS: tuple[dict[str, str], ...] = (
    {
        "stage": "单票日线更新",
        "command": (
            "python -m src.daily_bar_cli update-daily-bars "
            "--symbol 000001.SZ "
            "--start 2024-01-01 "
            "--end 2024-12-31"
        ),
        "description": "更新单只股票指定区间的 Daily Bars，并写入本地 SQLite。",
    },
    {
        "stage": "批量日线更新",
        "command": (
            "python -m src.daily_bar_cli batch-update-daily-bars "
            "--symbols-file symbols.txt "
            "--start-date 2024-01-01 "
            "--end-date 2024-12-31 "
            "--batch-size 100 "
            "--max-retries 2 "
            "--retry-backoff-seconds 1 "
            "--rate-limit-seconds 2 "
            "--report-json reports/daily_bar_batch_update_2024.json"
        ),
        "description": "生产化批量更新入口，支持股票去重、批次切分、失败隔离、重试、限速、dry-run 和 JSON 报告。",
    },
    {
        "stage": "旧版批量更新入口",
        "command": (
            "python -m src.daily_bar_cli update-daily-bars-batch "
            "--symbols 000001.SZ 600000.SH "
            "--start 2024-01-01 "
            "--end 2024-12-31"
        ),
        "description": "DailyBarService 原有批量更新入口，适合本地服务层快速验证。",
    },
    {
        "stage": "本地质量检查",
        "command": (
            "python -m src.daily_bar_cli check-daily-bars-quality "
            "--symbol 000001.SZ "
            "--start 2024-01-01 "
            "--end 2024-12-31"
        ),
        "description": "检查本地已存 Daily Bars 的必需列、空值、重复键、OHLC 合法性和日期覆盖。",
    },
    {
        "stage": "构建复权因子",
        "command": (
            "python -m src.daily_bar_cli build-adjust-factors "
            "--symbol 000001.SZ "
            "--start-date 2024-01-01 "
            "--end-date 2024-12-31"
        ),
        "description": "基于本地原始日线和 preclose 推导 qfq / hfq 复权因子。",
    },
    {
        "stage": "生成复权行情",
        "command": (
            "python -m src.daily_bar_cli adjust-daily-bars "
            "--symbol 000001.SZ "
            "--start-date 2024-01-01 "
            "--end-date 2024-12-31 "
            "--adjust qfq "
            "--keep-raw"
        ),
        "description": "生成 none / qfq / hfq 行情口径，volume 与 amount 保持原始口径。",
    },
    {
        "stage": "检查复权质量",
        "command": (
            "python -m src.daily_bar_cli check-adjustment-quality "
            "--symbol 000001.SZ "
            "--start-date 2024-01-01 "
            "--end-date 2024-12-31 "
            "--adjust qfq"
        ),
        "description": "检查复权因子缺失、非正值和重复键问题。",
    },
    {
        "stage": "查看修复审计报告",
        "command": (
            "python -m src.daily_bar_cli summarize-repair-reports "
            "--report-dir reports"
        ),
        "description": "汇总历史 repair audit JSON 报告，查看失败数、通过数和最近报告。",
    },
    {
        "stage": "最终 checkpoint",
        "command": (
            "python -m src.daily_bar_cli daily-bars-final-checkpoint "
            "--report-json reports/daily_bars_final_checkpoint.json "
            "--report-md reports/daily_bars_ops_guide.md"
        ),
        "description": "执行 Daily Bars 最终能力检查，并生成运维说明文档。",
    },
)

def utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def check_one_capability(
    capability: DailyBarCapability,
) -> DailyBarCapabilityCheckResult:
    try:
        module = importlib.import_module(capability.module)
    except Exception as exc:  # noqa: BLE001
        return DailyBarCapabilityCheckResult(
            key=capability.key,
            group=capability.group,
            module=capability.module,
            attributes=list(capability.attributes),
            description=capability.description,
            required=capability.required,
            ok=False,
            missing_attributes=list(capability.attributes),
            error=f"failed to import module: {exc}",
        )

    missing: list[str] = []

    for attr in capability.attributes:
        if not hasattr(module, attr):
            missing.append(attr)

    return DailyBarCapabilityCheckResult(
        key=capability.key,
        group=capability.group,
        module=capability.module,
        attributes=list(capability.attributes),
        description=capability.description,
        required=capability.required,
        ok=not missing,
        missing_attributes=missing,
        error=None if not missing else "missing required attributes",
    )


def run_daily_bar_final_checkpoint(
    capabilities: Iterable[DailyBarCapability] = DEFAULT_DAILY_BAR_CAPABILITIES,
) -> dict[str, Any]:
    checked_at = utc_now_iso()

    results = [check_one_capability(item) for item in capabilities]
    result_dicts = [item.to_dict() for item in results]

    required_results = [item for item in results if item.required]
    optional_results = [item for item in results if not item.required]

    required_passed = sum(1 for item in required_results if item.ok)
    required_failed = sum(1 for item in required_results if not item.ok)
    optional_passed = sum(1 for item in optional_results if item.ok)
    optional_failed = sum(1 for item in optional_results if not item.ok)

    ok = required_failed == 0

    return {
        "ok": ok,
        "checked_at": checked_at,
        "required_count": len(required_results),
        "required_passed": required_passed,
        "required_failed": required_failed,
        "optional_count": len(optional_results),
        "optional_passed": optional_passed,
        "optional_failed": optional_failed,
        "capabilities": result_dicts,
        "commands": list(DAILY_BAR_OPS_COMMANDS),
    }

def render_daily_bar_ops_markdown(
    checkpoint: dict[str, Any],
    *,
    title: str = "Daily Bars 数据层最终运维说明",
) -> str:
    lines: list[str] = []

    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"生成时间：{checkpoint.get('checked_at')}")
    lines.append("")
    lines.append("## 1. 最终 checkpoint 结论")
    lines.append("")

    if checkpoint.get("ok"):
        lines.append("`	ext")
        lines.append("Daily Bars 最终 checkpoint：PASS")
        lines.append("核心能力检查全部通过。")
        lines.append("`")
    else:
        lines.append("`	ext")
        lines.append("Daily Bars 最终 checkpoint：FAILED")
        lines.append("存在必需能力缺失，请先修复失败项。")
        lines.append("`")

    lines.append("")
    lines.append("## 2. 能力检查结果")
    lines.append("")
    lines.append("| 分组 | 能力 | 模块 | 状态 | 说明 |")
    lines.append("|---|---|---|---|---|")

    for item in checkpoint.get("capabilities", []):
        status = "PASS" if item.get("ok") else "FAILED"
        lines.append(
            "| {group} | {key} | {module} | {status} | {description} |".format(
                group=item.get("group", ""),
                key=item.get("key", ""),
                module=item.get("module", ""),
                status=status,
                description=item.get("description", ""),
            )
        )

    lines.append("")
    lines.append("## 3. 日常运维命令")
    lines.append("")

    for idx, command in enumerate(checkpoint.get("commands", []), start=1):
        lines.append(f"### 3.{idx} {command.get('stage')}")
        lines.append("")
        lines.append(command.get("description", ""))
        lines.append("")
        lines.append("`powershell")
        lines.append(command.get("command", ""))
        lines.append("`")
        lines.append("")

    lines.append("## 4. 建议日常流程")
    lines.append("")
    lines.append("`	ext")
    lines.append("1. 执行 update-daily-bars 或 batch-update-daily-bars 更新日线")
    lines.append("2. 执行 check-daily-bars-quality 检查本地行情质量")
    lines.append("3. 执行 build-adjust-factors / adjust-daily-bars 生成研究口径行情")
    lines.append("4. 执行 check-adjustment-quality 检查复权因子质量")
    lines.append("5. 执行 summarize-repair-reports 汇总历史修复审计报告")
    lines.append("6. 定期执行 daily-bars-final-checkpoint 生成最终检查报告")
    lines.append("`")
    lines.append("")

    lines.append("## 5. 当前阶段判断")
    lines.append("")
    lines.append("`	ext")
    lines.append("Daily Bars 已具备原始行情更新、批量生产化更新、缺口扫描、缺口修复、修复后复核、")
    lines.append("审计报告读取汇总、前复权 / 后复权行情生成、生产化批量更新，以及最终能力 checkpoint。")
    lines.append("当前可以作为数据层第一版稳定收口版本。")
    lines.append("`")
    lines.append("")

    return chr(10).join(lines)


def write_json_report(payload: dict[str, Any], path: str | Path) -> str:
    output_path = Path(path).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return str(output_path)


def write_markdown_report(markdown: str, path: str | Path) -> str:
    output_path = Path(path).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")
    return str(output_path)


def run_and_write_daily_bar_final_checkpoint(
    *,
    report_json: str | Path | None = None,
    report_md: str | Path | None = None,
) -> dict[str, Any]:
    checkpoint = run_daily_bar_final_checkpoint()

    if report_json:
        checkpoint["report_json"] = write_json_report(checkpoint, report_json)

    if report_md:
        markdown = render_daily_bar_ops_markdown(checkpoint)
        checkpoint["report_md"] = write_markdown_report(markdown, report_md)

    return checkpoint