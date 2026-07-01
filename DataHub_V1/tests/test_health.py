# tests/test_health.py

from src.health import SourceHealth


def test_initial_health_score():
    health = SourceHealth()

    score = health.get_score("baostock", 100)

    assert score == 100
    assert health.is_available("baostock")


def test_failure_lowers_score():
    health = SourceHealth(alpha=0.20, failure_threshold=3, cooldown_seconds=300)

    before = health.get_score("baostock", 100)

    health.mark_failure("baostock", "network error")

    after = health.get_score("baostock", 100)

    assert after is not None
    assert after < before


def test_source_enters_cooldown():
    health = SourceHealth(failure_threshold=2, cooldown_seconds=300)

    health.mark_failure("baostock", "error 1")
    health.mark_failure("baostock", "error 2")

    assert not health.is_available("baostock")
    assert health.get_score("baostock", 100) is None


def test_success_recovers_source():
    health = SourceHealth(failure_threshold=1, cooldown_seconds=300)

    health.mark_failure("baostock", "network error")
    assert not health.is_available("baostock")

    health.mark_success("baostock")
    assert health.is_available("baostock")

    state = health.get_state("baostock")
    assert state.consecutive_failures == 0
    assert state.last_error is None
