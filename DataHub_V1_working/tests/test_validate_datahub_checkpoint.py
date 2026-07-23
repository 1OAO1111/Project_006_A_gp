from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "validate_datahub_checkpoint.py"


def load_checkpoint_module():
    spec = importlib.util.spec_from_file_location(
        "validate_datahub_checkpoint",
        SCRIPT_PATH,
    )
    assert spec is not None
    assert spec.loader is not None

    module = importlib.util.module_from_spec(spec)
    sys.modules["validate_datahub_checkpoint"] = module
    spec.loader.exec_module(module)

    return module


def command_text(step):
    return " ".join(step.command)


def test_offline_steps_do_not_run_online_smoke():
    module = load_checkpoint_module()
    steps = module.offline_steps()
    assert len(steps) == 2
    names = [step.name for step in steps]
    commands = [command_text(step) for step in steps]
    assert names == ["offline pytest regression", "compileall src tests"]
    assert any("pytest" in command for command in commands)
    assert any("compileall" in command for command in commands)
    assert all("smoke_datahub_akshare_provider_router.py" not in command for command in commands)
    assert all("DATAHUB_RUN_AKSHARE_BAR_ONLINE" not in str(step.env) for step in steps)
    assert all(step.env is None for step in steps)


def test_offline_pytest_excludes_integration_markers():
    module = load_checkpoint_module()
    steps = module.offline_steps()
    pytest_step = steps[0]
    assert "pytest" in command_text(pytest_step)
    assert "tests" in command_text(pytest_step)
    assert "-m" in pytest_step.command
    assert "not integration and not slow_integration" in pytest_step.command


def test_online_steps_order_is_stable():
    module = load_checkpoint_module()

    steps = module.online_steps()

    assert [step.name for step in steps] == [
        "DataHub AkShare ProviderRouter online smoke",
        "DataHub BaoStock ProviderRouter online smoke",
        "online integration tests",
    ]


def test_online_steps_have_complete_online_env():
    module = load_checkpoint_module()

    steps = module.online_steps()

    for step in steps:
        assert step.env is not None
        assert step.env["DATAHUB_RUN_AKSHARE_BAR_ONLINE"] == "1"
        assert step.env["DATAHUB_RUN_BAOSTOCK_ONLINE"] == "1"


def test_slow_online_steps_are_env_gated():
    module = load_checkpoint_module()
    steps = module.slow_online_steps()
    assert len(steps) == 1
    step = steps[0]
    assert step.name == "slow online integration tests"
    assert "pytest" in command_text(step)
    assert "slow_integration" in step.command
    assert step.env is not None
    assert step.env["DATAHUB_RUN_AKSHARE_BAR_ONLINE"] == "1"
    assert step.env["DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE"] == "1"
    assert step.env["DATAHUB_RUN_BAOSTOCK_ONLINE"] == "1"
    assert step.env["RUN_SLOW_INTEGRATION"] == "1"


def test_build_steps_offline():
    module = load_checkpoint_module()
    steps = module.build_steps("offline")
    assert [step.name for step in steps] == ["offline pytest regression", "compileall src tests"]


def test_build_steps_online():
    module = load_checkpoint_module()

    steps = module.build_steps("online")

    assert [step.name for step in steps] == [
        "DataHub AkShare ProviderRouter online smoke",
        "DataHub BaoStock ProviderRouter online smoke",
        "online integration tests",
    ]

def test_build_steps_slow_online():
    module = load_checkpoint_module()
    steps = module.build_steps("slow-online")
    assert [step.name for step in steps] == ["slow online integration tests"]


def test_build_steps_all_order():
    module = load_checkpoint_module()

    steps = module.build_steps("all")

    assert [step.name for step in steps] == [
        "offline pytest regression",
        "compileall src tests",
        "DataHub AkShare ProviderRouter online smoke",
        "DataHub BaoStock ProviderRouter online smoke",
        "online integration tests",
        "slow online integration tests",
    ]

def test_build_steps_rejects_unknown_mode():
    module = load_checkpoint_module()
    with pytest.raises(ValueError, match="Unsupported mode"):
        module.build_steps("bad-mode")
