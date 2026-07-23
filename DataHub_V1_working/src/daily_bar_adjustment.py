from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd


class DailyBarAdjustmentError(ValueError):
    """Raised when daily-bar adjustment inputs are invalid."""


_DATE_CANDIDATES = ("trade_date", "date", "datetime")
_PRICE_COLUMNS = ("open", "high", "low", "close", "preclose")


def _date_column(frame: pd.DataFrame) -> str:
    for column in _DATE_CANDIDATES:
        if column in frame.columns:
            return column
    raise DailyBarAdjustmentError(
        "daily bars require one of: trade_date, date, datetime"
    )


def _prepare_bars(bars: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    if bars is None:
        raise DailyBarAdjustmentError("bars cannot be None")
    frame = bars.copy() if isinstance(bars, pd.DataFrame) else pd.DataFrame(bars)
    if frame.empty:
        date_col = next((c for c in _DATE_CANDIDATES if c in frame.columns), "trade_date")
        return frame, date_col
    date_col = _date_column(frame)
    frame[date_col] = pd.to_datetime(frame[date_col], errors="coerce")
    if frame[date_col].isna().any():
        raise DailyBarAdjustmentError("trade date contains invalid values")
    for column in ("close", "preclose"):
        if column not in frame.columns:
            raise DailyBarAdjustmentError(f"missing required column: {column}")
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame[["close", "preclose"]].isna().any().any():
        raise DailyBarAdjustmentError("close/preclose contain non-numeric values")
    return frame.sort_values(date_col).reset_index(drop=True), date_col


def build_daily_bar_adjustment_factors(bars: pd.DataFrame) -> pd.DataFrame:
    """Derive qfq/hfq factors from raw close and next-day preclose.

    For an ex-right date ``t`` BaoStock's ``preclose[t]`` is the comparable
    previous close after corporate-action adjustment.  Therefore the step
    ratio is ``preclose[t] / close[t-1]``.  QFQ anchors the latest observation
    at 1; HFQ anchors the earliest observation at 1.
    """

    frame, date_col = _prepare_bars(bars)
    output_columns = [date_col, "adjustment_ratio", "qfq_factor", "hfq_factor"]
    if "symbol" in frame.columns:
        output_columns.insert(0, "symbol")
    if frame.empty:
        return pd.DataFrame(columns=output_columns)

    prev_close = frame["close"].shift(1)
    ratio = frame["preclose"] / prev_close
    ratio = ratio.where(prev_close.notna(), 1.0)
    ratio = ratio.where(np.isfinite(ratio) & (ratio > 0), 1.0).astype(float)

    n = len(frame)
    qfq = np.ones(n, dtype=float)
    for idx in range(n - 1, 0, -1):
        qfq[idx - 1] = qfq[idx] * float(ratio.iloc[idx])

    hfq = np.ones(n, dtype=float)
    for idx in range(1, n):
        hfq[idx] = hfq[idx - 1] / float(ratio.iloc[idx])

    result = pd.DataFrame(
        {
            date_col: frame[date_col],
            "adjustment_ratio": ratio.to_numpy(dtype=float),
            "qfq_factor": qfq,
            "hfq_factor": hfq,
        }
    )
    if "symbol" in frame.columns:
        result.insert(0, "symbol", frame["symbol"].astype(str).to_numpy())
    return result[output_columns]


def normalize_daily_bar_adjustment_factors(
    factors: pd.DataFrame,
    *,
    adjust: str = "qfq",
    factor_column: str | None = None,
) -> pd.DataFrame:
    """Return factors with a normalized generic ``factor`` column.

    Existing ``qfq_factor``/``hfq_factor`` are used when present.  A custom
    column may be supplied for compatibility with externally prepared factors.
    """

    adjust = str(adjust).strip().lower()
    if adjust not in {"none", "qfq", "hfq"}:
        raise DailyBarAdjustmentError("adjust must be one of: none, qfq, hfq")
    frame = factors.copy() if isinstance(factors, pd.DataFrame) else pd.DataFrame(factors)
    if frame.empty:
        frame["factor"] = pd.Series(dtype="float64")
        return frame
    if adjust == "none":
        frame["factor"] = 1.0
        return frame
    source_column = factor_column or f"{adjust}_factor"
    if source_column not in frame.columns:
        raise DailyBarAdjustmentError(f"missing factor column: {source_column}")
    values = pd.to_numeric(frame[source_column], errors="coerce")
    if values.isna().any() or (~np.isfinite(values)).any() or (values <= 0).any():
        raise DailyBarAdjustmentError("adjustment factors must be finite and positive")
    anchor = float(values.iloc[-1] if adjust == "qfq" else values.iloc[0])
    if not np.isfinite(anchor) or anchor <= 0:
        raise DailyBarAdjustmentError("invalid adjustment-factor anchor")
    frame["factor"] = values / anchor
    return frame


def apply_daily_bar_adjustment(
    bars: pd.DataFrame,
    *,
    adjust: str = "qfq",
    keep_raw: bool = False,
    factors: pd.DataFrame | None = None,
    price_columns: Iterable[str] = _PRICE_COLUMNS,
) -> pd.DataFrame:
    """Apply none/qfq/hfq factors to price columns only.

    ``volume`` and ``amount`` are deliberately preserved, matching the README
    contract.  When ``keep_raw`` is true, ``raw_<column>`` copies are added.
    """

    adjust = str(adjust).strip().lower()
    if adjust not in {"none", "qfq", "hfq"}:
        raise DailyBarAdjustmentError("adjust must be one of: none, qfq, hfq")
    frame = bars.copy() if isinstance(bars, pd.DataFrame) else pd.DataFrame(bars)
    if frame.empty:
        frame["adjustment_factor"] = pd.Series(dtype="float64")
        frame["adjust"] = pd.Series(dtype="string")
        return frame
    date_col = _date_column(frame)
    frame[date_col] = pd.to_datetime(frame[date_col], errors="coerce")
    if frame[date_col].isna().any():
        raise DailyBarAdjustmentError("trade date contains invalid values")
    frame = frame.sort_values(date_col).reset_index(drop=True)

    if adjust == "none" and factors is None:
        factors = frame[[date_col]].copy()
        if "symbol" in frame.columns:
            factors.insert(0, "symbol", frame["symbol"].astype(str).to_numpy())
        factors["factor"] = 1.0
        normalized = factors
    else:
        if factors is None:
            factors = build_daily_bar_adjustment_factors(frame)
        normalized = normalize_daily_bar_adjustment_factors(factors, adjust=adjust)
    factor_date_col = _date_column(normalized)
    keys = [date_col]
    left = frame.copy()
    right = normalized[[factor_date_col, "factor"]].copy()
    if factor_date_col != date_col:
        right = right.rename(columns={factor_date_col: date_col})
    if "symbol" in left.columns and "symbol" in normalized.columns:
        keys = ["symbol", date_col]
        right = normalized[["symbol", factor_date_col, "factor"]].copy()
        if factor_date_col != date_col:
            right = right.rename(columns={factor_date_col: date_col})
    result = left.merge(right, on=keys, how="left", validate="many_to_one")
    if result["factor"].isna().any():
        raise DailyBarAdjustmentError("missing adjustment factor for one or more rows")

    for column in price_columns:
        if column not in result.columns:
            continue
        numeric = pd.to_numeric(result[column], errors="coerce")
        if keep_raw:
            result[f"raw_{column}"] = numeric
        result[column] = numeric * result["factor"]

    result = result.rename(columns={"factor": "adjustment_factor"})
    result["adjust"] = adjust
    return result


def evaluate_daily_bar_adjustment_quality(
    bars: pd.DataFrame,
    *,
    adjust: str = "qfq",
) -> dict:
    """Build a non-throwing adjustment-factor quality report."""

    try:
        factors = build_daily_bar_adjustment_factors(bars)
        normalized = normalize_daily_bar_adjustment_factors(factors, adjust=adjust)
        date_col = _date_column(normalized)
        factor = pd.to_numeric(normalized["factor"], errors="coerce")
        duplicate_count = int(normalized.duplicated(date_col).sum())
        if "symbol" in normalized.columns:
            duplicate_count = int(normalized.duplicated(["symbol", date_col]).sum())
        missing_count = int(factor.isna().sum())
        nonpositive_count = int((factor <= 0).sum())
        nonfinite_count = int((~np.isfinite(factor.fillna(np.nan))).sum())
        issues = []
        if duplicate_count:
            issues.append({"type": "duplicate_factor_key", "count": duplicate_count})
        if missing_count:
            issues.append({"type": "missing_factor", "count": missing_count})
        if nonpositive_count:
            issues.append({"type": "nonpositive_factor", "count": nonpositive_count})
        if nonfinite_count:
            issues.append({"type": "nonfinite_factor", "count": nonfinite_count})
        return {
            "ok": not issues,
            "adjust": adjust,
            "rows": int(len(normalized)),
            "duplicate_count": duplicate_count,
            "missing_factor_count": missing_count,
            "nonpositive_factor_count": nonpositive_count,
            "nonfinite_factor_count": nonfinite_count,
            "factor_min": None if factor.empty else float(factor.min()),
            "factor_max": None if factor.empty else float(factor.max()),
            "issues": issues,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "adjust": adjust,
            "rows": int(len(bars)) if hasattr(bars, "__len__") else 0,
            "error": str(exc),
            "error_type": type(exc).__name__,
            "issues": [{"type": "factor_build_error", "error": str(exc)}],
        }
