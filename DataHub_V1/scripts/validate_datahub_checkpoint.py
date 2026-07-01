from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Step:
    name: str
    command: list[str]
    env: dict[str, str] | None = None


def _format_command(command: list[str]) -> str:
    return " ".join(command)


def _run_step(step: Step) -> None:
    print("\n" + "=" * 88)
    print(f"[RUN] {step.name}")
    print(f"[CMD] {_format_command(step.command)}")
    print("=" * 88)

    env = os.environ.copy()
    if step.env:
        env.update(step.env)

    started_at = time.perf_counter()

    result = subprocess.run(
        step.command,
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
    )

    elapsed = time.perf_counter() - started_at

    if result.returncode != 0:
        print("\n" + "!" * 88)
        print(f"[FAIL] {step.name}")
        print(f"[EXIT] {result.returncode}")
        print(f"[TIME] {elapsed:.2f}s")
        print("!" * 88)
        raise SystemExit(result.returncode)

    print("\n" + "-" * 88)
    print(f"[PASS] {step.name}")
    print(f"[TIME] {elapsed:.2f}s")
    print("-" * 88)


def _python_module(*args: str) -> list[str]:
    return [sys.executable, "-m", *args]


def _python_script(script_path: str) -> list[str]:
    return [sys.executable, script_path]


def offline_steps() -> list[Step]:
    return [
        Step(
            name="offline pytest regression",
            command=_python_module(
                "pytest",
                "tests",
                "-v",
                "-m",
                "not integration and not slow_integration",
            ),
        ),
        Step(
            name="compileall src tests",
            command=_python_module("compileall", "src", "tests"),
        ),
    ]


def online_steps() -> list[Step]:
    online_env = {
        "DATAHUB_RUN_AKSHARE_BAR_ONLINE": "1",
        "DATAHUB_RUN_BAOSTOCK_ONLINE": "1",
    }

    return [
        Step(
            name="DataHub AkShare ProviderRouter online smoke",
            command=_python_script("scripts/smoke_datahub_akshare_provider_router.py"),
            env=online_env,
        ),
        Step(
            name="DataHub BaoStock ProviderRouter online smoke",
            command=_python_script("scripts/smoke_datahub_baostock_provider_router.py"),
            env=online_env,
        ),
        Step(
            name="online integration tests",
            command=_python_module(
                "pytest",
                "tests",
                "-v",
                "-m",
                "integration and not slow_integration",
            ),
            env=online_env,
        ),
    ]


def slow_online_steps() -> list[Step]:
    slow_env = {
        "DATAHUB_RUN_AKSHARE_BAR_ONLINE": "1",
        "DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE": "1",
        "DATAHUB_RUN_BAOSTOCK_ONLINE": "1",
        "RUN_SLOW_INTEGRATION": "1",
    }

    return [
        Step(
            name="slow online integration tests",
            command=_python_module(
                "pytest",
                "tests",
                "-v",
                "-s",
                "-m",
                "slow_integration",
            ),
            env=slow_env,
        ),
    ]


def build_steps(mode: str) -> list[Step]:
    if mode == "offline":
        return offline_steps()

    if mode == "online":
        return online_steps()

    if mode == "slow-online":
        return slow_online_steps()

    if mode == "all":
        return offline_steps() + online_steps() + slow_online_steps()

    raise ValueError(f"Unsupported mode: {mode}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate DataHub_V1 checkpoint status.",
    )

    parser.add_argument(
        "--mode",
        choices=["offline", "online", "slow-online", "all"],
        default="offline",
        help=(
            "offline: local regression + compileall; "
            "online: AkShare ProviderRouter smoke + non-slow integration; "
            "slow-online: env-gated slow online tests; "
            "all: run every group."
        ),
    )

    return parser.parse_args()


def main() -> int:
    args = parse_args()
    steps = build_steps(args.mode)

    print(f"[PROJECT] {PROJECT_ROOT}")
    print(f"[MODE] {args.mode}")
    print(f"[STEPS] {len(steps)}")

    started_at = time.perf_counter()

    for step in steps:
        _run_step(step)

    elapsed = time.perf_counter() - started_at

    print("\n" + "#" * 88)
    print(f"[ALL PASS] mode={args.mode}")
    print(f"[TOTAL TIME] {elapsed:.2f}s")
    print("#" * 88)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
