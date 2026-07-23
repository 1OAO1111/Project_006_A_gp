# src/health.py

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Callable


@dataclass
class SourceState:
    """单个数据源运行时健康状态。"""

    success_rate: float = 1.0
    consecutive_failures: int = 0
    total_successes: int = 0
    total_failures: int = 0
    last_error: str | None = None
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    cooldown_until: datetime | None = None


class SourceHealth:
    """
    数据源健康度追踪。

    说明：
    1. 使用指数移动平均更新成功率；
    2. 连续失败达到阈值后进入冷却；
    3. 冷却中的数据源不会参加 auto 路由；
    4. 一次成功会清除连续失败和冷却状态。

    当前版本为进程内状态：
    Python 进程退出后会重置。
    """

    def __init__(
        self,
        alpha: float = 0.20,
        failure_threshold: int = 3,
        cooldown_seconds: int = 300,
        now_func: Callable[[], datetime] | None = None,
    ):
        if not 0 < alpha <= 1:
            raise ValueError("alpha 必须位于 (0, 1]")

        if failure_threshold < 1:
            raise ValueError(
                "failure_threshold 必须大于等于 1"
            )

        if cooldown_seconds < 0:
            raise ValueError(
                "cooldown_seconds 不能为负数"
            )

        self.alpha = alpha
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds

        self._states: dict[str, SourceState] = {}
        self._lock = RLock()

        self._now_func = now_func or (
            lambda: datetime.now(timezone.utc)
        )

    def register(self, source: str) -> SourceState:
        source = self._normalize_source(source)

        with self._lock:
            if source not in self._states:
                self._states[source] = SourceState()

            return self._states[source]

    def mark_success(self, source: str):
        source = self._normalize_source(source)
        now = self._now_func()

        with self._lock:
            state = self.register(source)

            state.success_rate = (
                (1 - self.alpha) * state.success_rate
                + self.alpha
            )

            state.success_rate = min(
                1.0, max(0.0, state.success_rate)
            )

            state.total_successes += 1
            state.consecutive_failures = 0
            state.last_success_at = now
            state.last_error = None
            state.cooldown_until = None

    def mark_failure(self, source: str, error: Exception | str):
        source = self._normalize_source(source)
        now = self._now_func()

        with self._lock:
            state = self.register(source)

            state.success_rate = (
                (1 - self.alpha) * state.success_rate
            )

            state.success_rate = min(
                1.0, max(0.0, state.success_rate)
            )

            state.total_failures += 1
            state.consecutive_failures += 1
            state.last_failure_at = now
            state.last_error = str(error)

            if (
                state.consecutive_failures
                >= self.failure_threshold
            ):
                state.cooldown_until = (
                    now
                    + timedelta(seconds=self.cooldown_seconds)
                )

    def mark_empty(self, source: str):
        """空数据不计入失败。"""
        source = self._normalize_source(source)

        with self._lock:
            self.register(source)

    def is_available(self, source: str) -> bool:
        source = self._normalize_source(source)
        now = self._now_func()

        with self._lock:
            state = self.register(source)

            if state.cooldown_until is None:
                return True

            if now >= state.cooldown_until:
                state.cooldown_until = None
                return True

            return False

    def get_score(
        self,
        source: str,
        base_priority: float,
    ) -> float | None:
        source = self._normalize_source(source)

        with self._lock:
            state = self.register(source)

            if not self.is_available(source):
                return None

            reliability = max(state.success_rate, 0.05)

            failure_penalty = (
                1
                / (1 + 0.25 * state.consecutive_failures)
            )

            return (
                float(base_priority)
                * reliability
                * failure_penalty
            )

    def get_state(self, source: str) -> SourceState:
        source = self._normalize_source(source)

        with self._lock:
            return self.register(source)

    def reset(self, source: str | None = None):
        with self._lock:
            if source is None:
                self._states.clear()
                return

            source = self._normalize_source(source)
            self._states[source] = SourceState()

    def snapshot(self) -> list[dict]:
        now = self._now_func()
        rows: list[dict] = []

        with self._lock:
            for source, state in self._states.items():
                available = self.is_available(source)

                cooldown_remaining = 0.0

                if (
                    state.cooldown_until is not None
                    and state.cooldown_until > now
                ):
                    cooldown_remaining = (
                        state.cooldown_until - now
                    ).total_seconds()

                rows.append({
                    "source": source,
                    "success_rate": state.success_rate,
                    "consecutive_failures": state.consecutive_failures,
                    "total_successes": state.total_successes,
                    "total_failures": state.total_failures,
                    "available": available,
                    "cooldown_remaining_seconds": max(0.0, cooldown_remaining),
                    "last_error": state.last_error,
                    "last_success_at": state.last_success_at,
                    "last_failure_at": state.last_failure_at,
                    "cooldown_until": state.cooldown_until,
                })

        return rows

    @staticmethod
    def _normalize_source(source: str) -> str:
        if not source:
            raise ValueError("source 不能为空")

        return str(source).strip().lower()
