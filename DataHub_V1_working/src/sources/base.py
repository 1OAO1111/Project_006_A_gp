# src/sources/base.py

from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod

import pandas as pd

from src.config import MAX_RETRIES, RETRY_DELAY


class SourceError(Exception):
    """数据源基础异常。"""


class EmptyDataError(SourceError):
    """数据源返回空数据。"""


class SourceDataQualityError(SourceError):
    """数据源返回的数据存在质量问题。"""


class BaseSource(ABC):
    """
    所有数据源适配器的基类。

    统一负责：
    1. 参数入口
    2. 自动重试
    3. 指数退避
    4. 空数据检测
    5. 返回类型检测
    """

    name = "base"

    def __init__(
        self,
        max_retries: int = MAX_RETRIES,
        retry_delay: float = RETRY_DELAY,
    ):
        if max_retries < 1:
            raise ValueError("max_retries 必须大于等于 1")

        if retry_delay < 0:
            raise ValueError("retry_delay 不能为负数")

        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def fetch_bars(
        self,
        symbol: str,
        freq: str,
        start,
        end,
        adjust: str = "none",
    ) -> pd.DataFrame:
        """
        标准 K线获取入口。

        子类只需要实现 _fetch_bars_impl()。
        """

        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                df = self._fetch_bars_impl(
                    symbol=symbol,
                    freq=freq,
                    start=start,
                    end=end,
                    adjust=adjust,
                )

                if df is None:
                    raise EmptyDataError(
                        f"{self.name} 返回 None："
                        f"{symbol}, {freq}, {start} ~ {end}"
                    )

                if not isinstance(df, pd.DataFrame):
                    raise SourceError(
                        f"{self.name} 返回类型错误："
                        f"期望 pandas.DataFrame，实际为 {type(df)}"
                    )

                if df.empty:
                    raise EmptyDataError(
                        f"{self.name} 返回空数据："
                        f"{symbol}, {freq}, {start} ~ {end}"
                    )

                return df

            except (EmptyDataError, SourceDataQualityError):
                # 空数据和质量问题通常不是重试可以解决的。
                raise

            except (ValueError, TypeError, NotImplementedError):
                # 参数错误和程序设计错误不应重复请求。
                raise

            except Exception as exc:
                last_error = exc

                if attempt >= self.max_retries:
                    break

                sleep_seconds = self.retry_delay * (2 ** (attempt - 1))
                sleep_seconds += random.uniform(0, 0.5)

                time.sleep(sleep_seconds)

        raise SourceError(
            f"{self.name} 获取数据失败，"
            f"已重试 {self.max_retries} 次；"
            f"最后错误：{last_error}"
        ) from last_error

    @abstractmethod
    def _fetch_bars_impl(
        self,
        symbol: str,
        freq: str,
        start,
        end,
        adjust: str,
    ) -> pd.DataFrame:
        """子类实现具体的数据获取逻辑。"""

        raise NotImplementedError
