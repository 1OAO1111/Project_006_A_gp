# tests/test_router.py

from src.health import SourceHealth
from src.router import SourceRouter


def create_router(failure_threshold=3):
    health = SourceHealth(
        failure_threshold=failure_threshold,
        cooldown_seconds=300,
    )

    router = SourceRouter(
        health=health,
        source_enabled={
            "baostock": True,
            "akshare": True,
        },
        capabilities={
            "baostock": {"5m", "15m", "30m", "60m", "1d"},
            "akshare": {"1m", "5m", "15m", "30m", "60m", "1d"},
        },
        base_priority={
            "1m": {"akshare": 100},
            "1d": {"baostock": 100, "akshare": 90},
        },
    )

    return health, router


def test_daily_prefers_baostock():
    health, router = create_router()

    sources = router.get_sources(
        freq="1d",
        registered_sources={"baostock", "akshare"},
        requested_source="auto",
    )

    assert sources == ["baostock", "akshare"]


def test_one_minute_only_uses_akshare():
    health, router = create_router()

    sources = router.get_sources(
        freq="1m",
        registered_sources={"baostock", "akshare"},
        requested_source="auto",
    )

    assert sources == ["akshare"]


def test_failed_baostock_is_degraded():
    health, router = create_router(failure_threshold=1)

    health.mark_failure("baostock", "network error")

    sources = router.get_sources(
        freq="1d",
        registered_sources={"baostock", "akshare"},
        requested_source="auto",
    )

    assert sources == ["akshare"]


def test_explicit_source_ignores_cooldown():
    health, router = create_router(failure_threshold=1)

    health.mark_failure("baostock", "network error")

    sources = router.get_sources(
        freq="1d",
        registered_sources={"baostock", "akshare"},
        requested_source="baostock",
    )

    assert sources == ["baostock"]
