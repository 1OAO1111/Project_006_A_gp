# src/router.py

from __future__ import annotations

from collections.abc import Iterable

from src.config import (
    SOURCE_BASE_PRIORITY,
    SOURCE_CAPABILITIES,
    SOURCE_ENABLED,
)
from src.health import SourceHealth


class SourceRouter:
    """
    数据源动态路由器。

    auto 路由依据：
    1. 数据源是否启用；
    2. 数据源是否已注册；
    3. 数据源是否支持请求周期；
    4. 数据源是否处于冷却；
    5. 基础优先级 x 实时健康度。
    """

    def __init__(
        self,
        health: SourceHealth,
        base_priority: dict | None = None,
        capabilities: dict | None = None,
        source_enabled: dict | None = None,
    ):
        self.health = health

        self.base_priority = (
            base_priority
            if base_priority is not None
            else SOURCE_BASE_PRIORITY
        )

        self.capabilities = (
            capabilities
            if capabilities is not None
            else SOURCE_CAPABILITIES
        )

        self.source_enabled = (
            source_enabled
            if source_enabled is not None
            else SOURCE_ENABLED
        )

    def get_sources(
        self,
        freq: str,
        registered_sources: Iterable[str],
        requested_source: str = "auto",
    ) -> list[str]:
        freq = str(freq).strip().lower()

        registered = {
            str(source).strip().lower()
            for source in registered_sources
        }

        requested_source = (
            str(requested_source)
            .strip()
            .lower()
        )

        if requested_source != "auto":
            return self._resolve_explicit_source(
                source=requested_source,
                freq=freq,
                registered=registered,
            )

        priority_config = self.base_priority.get(freq, {})

        candidates: list[tuple[str, float, float]] = []

        for source in registered:
            if not self.source_enabled.get(source, True):
                continue

            if not self.supports(source, freq):
                continue

            base_score = float(priority_config.get(source, 0))

            if base_score <= 0:
                continue

            self.health.register(source)

            dynamic_score = self.health.get_score(
                source=source,
                base_priority=base_score,
            )

            if dynamic_score is None:
                continue

            candidates.append(
                (source, dynamic_score, base_score)
            )

        candidates.sort(
            key=lambda item: (item[1], item[2], item[0]),
            reverse=True,
        )

        return [source for source, _, _ in candidates]

    def _resolve_explicit_source(
        self,
        source: str,
        freq: str,
        registered: set[str],
    ) -> list[str]:
        if source not in registered:
            raise ValueError(
                f"数据源未注册：{source}；"
                f"当前已注册：{sorted(registered)}"
            )

        if not self.source_enabled.get(source, True):
            raise ValueError(f"数据源已禁用：{source}")

        if not self.supports(source, freq):
            raise ValueError(
                f"数据源 {source} 不支持周期 {freq}"
            )

        self.health.register(source)

        return [source]

    def supports(self, source: str, freq: str) -> bool:
        source = str(source).strip().lower()
        freq = str(freq).strip().lower()

        return freq in self.capabilities.get(source, set())

    def rank_details(
        self,
        freq: str,
        registered_sources: Iterable[str],
    ) -> list[dict]:
        freq = str(freq).strip().lower()

        registered = {
            str(source).strip().lower()
            for source in registered_sources
        }

        rows: list[dict] = []

        priority_config = self.base_priority.get(freq, {})

        for source in sorted(registered):
            enabled = self.source_enabled.get(source, True)
            supported = self.supports(source, freq)

            base_score = float(priority_config.get(source, 0))

            self.health.register(source)

            available = self.health.is_available(source)

            dynamic_score = None

            if enabled and supported and available and base_score > 0:
                dynamic_score = self.health.get_score(
                    source, base_score
                )

            state = self.health.get_state(source)

            rows.append({
                "source": source,
                "freq": freq,
                "enabled": enabled,
                "supported": supported,
                "available": available,
                "base_score": base_score,
                "success_rate": state.success_rate,
                "consecutive_failures": state.consecutive_failures,
                "dynamic_score": dynamic_score,
            })

        rows.sort(
            key=lambda row: (
                row["dynamic_score"]
                if row["dynamic_score"] is not None
                else -1
            ),
            reverse=True,
        )

        return rows
