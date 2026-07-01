from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest



PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_script_module(script_name: str):
    script_path = PROJECT_ROOT / "scripts" / script_name

    spec = importlib.util.spec_from_file_location(
        script_name.replace(".py", ""),
        script_path,
    )
    assert spec is not None
    assert spec.loader is not None

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


@pytest.mark.parametrize(
    ("script_name", "env_name"),
    [
        (
            "smoke_datahub_akshare_provider_router.py",
            "DATAHUB_RUN_AKSHARE_BAR_ONLINE",
        ),
        (
            "smoke_datahub_baostock_provider_router.py",
            "DATAHUB_RUN_BAOSTOCK_ONLINE",
        ),
    ],
)
def test_provider_router_online_smoke_skips_by_default(
    script_name,
    env_name,
    monkeypatch,
    capsys,
):
    module = load_script_module(script_name)

    monkeypatch.delenv(env_name, raising=False)

    exit_code = module.main()

    captured = capsys.readouterr()

    assert exit_code == 0
    assert "SKIPPED" in captured.out
    assert f"{env_name}=1" in captured.out


def test_baostock_smoke_uses_no_temporary_router():
    script_path = PROJECT_ROOT / "scripts" / "smoke_datahub_baostock_provider_router.py"

    source = script_path.read_text(encoding="utf-8")

    assert "class SingleBaoStockRouter" not in source
    assert "inspect.signature" not in source
    assert "build_default_bar_provider_router" in source