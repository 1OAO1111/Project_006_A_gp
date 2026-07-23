from __future__ import annotations

import io
import json

from src.daily_bar_cli import main


def test_final_checkpoint_command_is_wired(tmp_path, capsys):
    stdout = io.StringIO()
    stderr = io.StringIO()
    json_path = tmp_path / "checkpoint.json"
    md_path = tmp_path / "ops.md"

    code = main(
        [
            "daily-bars-final-checkpoint",
            "--report-json", str(json_path),
            "--report-md", str(md_path),
        ],
        stdout=stdout,
        stderr=stderr,
    )

    captured = capsys.readouterr()
    payload = json.loads(stdout.getvalue())
    assert code in {0, 1}
    assert "unknown command" not in stderr.getvalue()
    assert "capabilities" in payload
    assert json_path.exists()
    assert md_path.exists()


def test_batch_update_command_dry_run_is_wired(capsys):
    stdout = io.StringIO()
    stderr = io.StringIO()

    code = main(
        [
            "batch-update-daily-bars",
            "--symbols", "000001.SZ,600000.SH",
            "--start-date", "2024-01-01",
            "--end-date", "2024-01-31",
            "--dry-run",
        ],
        stdout=stdout,
        stderr=stderr,
    )

    captured = capsys.readouterr()
    assert code in {0, 1, 2}
    assert "unknown command" not in stderr.getvalue()
    assert "unknown command" not in captured.out
