"""Unified release check entry point.

Usage:
    python -m scripts.release_check

Checks:
1. No prohibited files in release package
2. compileall src tests scripts
3. pytest (offline only)
4. Build wheel
5. Check wheel contents
6. Install wheel in temp dir
7. Console script smoke (--help)
8. Machine-readable JSON summary

Any failure returns non-zero exit code.
"""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


PROHIBITED_PATTERNS = [
    "work/",
    "*.duckdb",
    "*.sqlite",
    "*.sqlite3",
    "*.db",
]


def _check_prohibited_files():
    violations = []
    for pattern in PROHIBITED_PATTERNS:
        if "*" in pattern or "." in pattern.split("/")[-1]:
            for root_dir, dirs, files in os.walk(str(PROJECT_ROOT)):
                # Skip venv/git/cache; keep data/ but skip known runtime subdirs
                skip_dirs = {".git", "__pycache__", ".venv", "venv"}
                # Allow data/raw/, data/processed/, data/archive_state/ but still check for *.duckdb etc.
                dirs[:] = [d for d in dirs if d not in skip_dirs]
                for f in files:
                    full = Path(root_dir) / f
                    rel = str(full.relative_to(PROJECT_ROOT))
                    if fnmatch.fnmatch(rel, pattern):
                        violations.append(rel)
        else:
            p = PROJECT_ROOT / pattern.rstrip("/")
            if p.exists():
                violations.append(pattern)
    ok = len(violations) == 0
    return ok, violations


def _run_compileall():
    try:
        result = subprocess.run(
            [sys.executable, "-m", "compileall", "-q", "src", "tests", "scripts"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        return result.returncode == 0, result.stdout + result.stderr
    except Exception as exc:
        return False, str(exc)


def _run_offline_pytest():
    try:
        result = subprocess.run(
            [
                sys.executable, "-m", "pytest",
                "--cache-clear", "-q",
                "-m", "not integration and not slow_integration",
                "--tb=short",
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=300,
        )
        return result.returncode == 0, result.stdout + result.stderr
    except Exception as exc:
        return False, str(exc)


def _clean_build_artifacts():
    """Remove stale build/dist/egg-info and runtime artifacts before building."""
    for d in ["build", "dist"]:
        pp = PROJECT_ROOT / d
        if pp.exists():
            import shutil
            shutil.rmtree(str(pp))
    for pp in PROJECT_ROOT.glob("*.egg-info"):
        if pp.is_dir():
            import shutil
            shutil.rmtree(str(pp))
    # Clean runtime data that tests may recreate
    duckdb = PROJECT_ROOT / "data" / "duckdb" / "market.duckdb"
    if duckdb.exists():
        duckdb.unlink()


def _build_wheel():
    try:
        result = subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--no-isolation"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode != 0:
            return False, result.stdout + result.stderr
        dist_dir = PROJECT_ROOT / "dist"
        wheels = list(dist_dir.glob("*.whl"))
        if wheels:
            return True, str(wheels[0])
        return False, "No wheel found after build"
    except FileNotFoundError:
        return False, "python -m build not available (install build package)"
    except Exception as exc:
        return False, str(exc)


def _check_wheel_contents(wheel_path):
    """Check wheel contains src/, scripts/, entry_points, and correct version."""
    import zipfile
    issues = []
    try:
        with zipfile.ZipFile(wheel_path) as zf:
            names = zf.namelist()

            has_src = any(n.startswith("src/") or n.startswith("src.") for n in names)
            if not has_src:
                issues.append("Wheel does not contain src/ package")

            has_scripts = any(n.startswith("scripts/") for n in names)
            if not has_scripts:
                issues.append("Wheel does not contain scripts/ package")

            ep_files = [n for n in names if n.endswith("entry_points.txt")]
            if not ep_files:
                issues.append("Wheel missing entry_points.txt")
            else:
                ep_content = zf.read(ep_files[0]).decode("utf-8")
                for script in [
                    "datahub-daily-bars",
                    "datahub-run-daily-archive",
                    "datahub-sync-trading-calendar",
                    "datahub-build-archive-dashboard",
                    "datahub-validate-checkpoint",
                ]:
                    if script not in ep_content:
                        issues.append(f"Console script {script} not in entry_points.txt")

            meta_files = [n for n in names if n.endswith("/METADATA")]
            if meta_files:
                meta = zf.read(meta_files[0]).decode("utf-8")
                if "Version: 1.0.2rc1" not in meta:
                    issues.append(f"Wheel version mismatch (expected 1.0.2rc1)")
    except Exception as exc:
        issues.append(f"Cannot read wheel: {exc}")
    return len(issues) == 0, issues


def _install_and_smoke(wheel_path):
    """Real smoke test: install wheel in temp venv and run console script --help.

    Uses sys.executable directly (no pip upgrade step) to keep runtime under 60s.
    """
    issues = []
    expected_scripts = [
        "datahub-daily-bars",
        "datahub-run-daily-archive",
        "datahub-sync-trading-calendar",
        "datahub-build-archive-dashboard",
        "datahub-validate-checkpoint",
    ]
    try:
        with tempfile.TemporaryDirectory(prefix="release_smoke_") as tmpdir:
            venv_path = Path(tmpdir) / "venv"
            subprocess.run(
                [sys.executable, "-m", "venv", str(venv_path)],
                check=True, capture_output=True, timeout=30,
            )
            pip = venv_path / "Scripts" / "pip.exe"
            python = venv_path / "Scripts" / "python.exe"

            # Install wheel directly (skip pip upgrade for speed)
            # Install wheel with dependencies, but use --no-build-isolation so it
            # reuses packages already available in the host environment. This is
            # much faster than downloading and building deps from scratch.
            subprocess.run(
                [str(pip), "install", "--no-build-isolation", wheel_path],
                check=True, capture_output=True, timeout=180,
            )

            for script in expected_scripts:
                exe = venv_path / "Scripts" / (script + ".exe")
                if exe.exists():
                    result = subprocess.run(
                        [str(exe), "--help"],
                        capture_output=True, text=True, timeout=15,
                    )
                    if result.returncode != 0:
                        issues.append(f"{script} --help failed (exit {result.returncode}): {result.stderr[:200]}")
                else:
                    # Try via python -m
                    result = subprocess.run(
                        [str(python), "-m", script, "--help"],
                        capture_output=True, text=True, timeout=15,
                    )
                    if result.returncode != 0:
                        issues.append(f"{script} (via python -m) --help failed: {result.stderr[:200]}")
    except subprocess.TimeoutExpired as exc:
        issues.append(f"Smoke test timed out: {exc}")
    except Exception as exc:
        issues.append(f"Smoke test failed: {exc}")

    return len(issues) == 0, issues

def main():
    results = {}
    overall_ok = True
    # Clean stale artifacts first
    _clean_build_artifacts()

    steps = [
        ("prohibited_files", _check_prohibited_files),
        ("compileall", _run_compileall),
        ("pytest_offline", _run_offline_pytest),
        ("build_wheel", _build_wheel),
    ]

    for name, func in steps:
        try:
            ok, detail = func()
            if isinstance(detail, list):
                results[name] = {"ok": ok, "detail": ", ".join(detail[:10]) if detail else ""}
            else:
                results[name] = {"ok": ok, "detail": detail if isinstance(detail, str) else ""}
            if not ok:
                overall_ok = False
        except Exception as exc:
            results[name] = {"ok": False, "detail": str(exc)}
            overall_ok = False

    build_ok = results.get("build_wheel", {}).get("ok", False)
    if build_ok:
        dist_dir = PROJECT_ROOT / "dist"
        wheels = list(dist_dir.glob("*.whl"))
        if wheels:
            wp = str(wheels[0])
            ok, issues = _check_wheel_contents(wp)
            results["wheel_contents"] = {"ok": ok, "issues": issues}
            if not ok:
                overall_ok = False
            ok, issues = _install_and_smoke(wp)
            results["console_script_smoke"] = {"ok": ok, "issues": issues}
            if not ok:
                overall_ok = False

    results["overall_ok"] = overall_ok
    results["timestamp"] = datetime.now(timezone.utc).isoformat()

    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
