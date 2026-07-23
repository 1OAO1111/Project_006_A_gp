from __future__ import annotations

import os
import re
from typing import Any, Optional

import pandas as pd
import requests

from src.providers.bars_base import (
    BAR_OUTPUT_COLUMNS,
    BarProvider,
    BarProviderError,
    BarRequest,
    UnsupportedBarFrequencyError,
    validate_and_normalize_bar_dataframe,
)


FREE_STOCKDB_SOURCE = "free_stockdb"


class FreeStockDBBarProviderError(BarProviderError):
    pass


class FreeStockDBUnavailableError(FreeStockDBBarProviderError):
    retryable = True


class FreeStockDBQueryError(FreeStockDBBarProviderError):
    retryable = False


class FreeStockDBResponseError(FreeStockDBBarProviderError):
    retryable = False


class FreeStockDBSchemaError(FreeStockDBBarProviderError):
    retryable = False


class FreeStockDBBarProvider(BarProvider):
    name = FREE_STOCKDB_SOURCE
    supported_frequencies = frozenset({"1m"})

    _DATE_COLUMNS = ("date", "datetime", "时间", "日期")
    _OPEN_COLUMNS = ("open", "开盘", "开盘价")
    _HIGH_COLUMNS = ("high", "最高", "最高价")
    _LOW_COLUMNS = ("low", "最低", "最低价")
    _CLOSE_COLUMNS = ("close", "收盘", "收盘价")
    _VOLUME_COLUMNS = ("volume", "vol", "成交量")
    _AMOUNT_COLUMNS = ("amount", "turnover", "成交额")

    def __init__(self, *, base_url=None, timeout_seconds=5.0, session=None, volume_multiplier=None):
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be > 0.")
        self._base_url = self._resolve_base_url(base_url)
        self.timeout_seconds = float(timeout_seconds)
        self.session = session or requests.Session()
        self.volume_multiplier = self._resolve_volume_multiplier(volume_multiplier)

    def close(self):
        if self.session is not None:
            try:
                self.session.close()
            except Exception:
                pass

    def check_health(self) -> bool:
        """
        Health check by issuing a minimal valid query against free-stockdb.

        Returns True when the service responds with valid JSON (even if empty).
        Raises FreeStockDBUnavailableError on connection/timeout failures.
        Raises FreeStockDBResponseError on malformed responses.
        """
        params = {
            "cmd": "vals",
            "t": "??k",
            "k1": "key:000001",
            "k2": "fwd:20260101000000,20260101000000",
        }
        try:
            response = self.session.get(
                self._base_url, params=params, timeout=self.timeout_seconds
            )
            response.raise_for_status()
        except requests.exceptions.ConnectionError as exc:
            raise FreeStockDBUnavailableError(
                f"free-stockdb service unavailable at {self._base_url}: {exc}"
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise FreeStockDBUnavailableError(
                f"free-stockdb request timed out: {exc}"
            ) from exc
        except requests.exceptions.HTTPError as exc:
            # HTTP 400/404 etc. still means the service is listening; treat as healthy.
            return True

        try:
            response.json()
        except ValueError as exc:
            raise FreeStockDBResponseError(
                f"free-stockdb health check received invalid JSON: {exc}"
            ) from exc

        return True

    @staticmethod
    def _resolve_base_url(base_url):
        if base_url is not None:
            return base_url.rstrip("/")
        env_url = os.environ.get("FREE_STOCKDB_BASE_URL")
        if env_url:
            return env_url.rstrip("/")
        return "http://127.0.0.1:7899"

    @staticmethod
    def _resolve_volume_multiplier(volume_multiplier):
        if volume_multiplier is not None:
            value = float(volume_multiplier)
            if value <= 0:
                raise ValueError("volume_multiplier must be > 0.")
            return value
        env_value = os.environ.get("FREE_STOCKDB_VOLUME_MULTIPLIER")
        if env_value is not None:
            value = float(env_value)
            if value <= 0:
                raise ValueError("volume_multiplier must be > 0.")
            return value
        return 1.0

    def supports_frequency(self, frequency):
        normalized = str(frequency).strip().lower()
        return normalized in self.supported_frequencies

    def _get_bars(self, request):
        frequency = request.frequency
        if frequency not in self.supported_frequencies:
            raise UnsupportedBarFrequencyError(
                f"FreeStockDB does not support frequency={frequency!r}. "
                f"Supported frequencies: {sorted(self.supported_frequencies)}"
            )
        symbol = request.symbol
        start = request.start
        end = request.end
        adjust = request.adjust
        return self._query_bars(symbol=symbol, frequency=frequency, start=start, end=end, adjust=adjust)

    def get_bars(self, request):
        return self._get_bars(request)

    def fetch_bars(self, request):
        return self._get_bars(request)

    def _query_bars(self, *, symbol, frequency, start, end, adjust=None):
        adjust_value = self._normalize_adjust(adjust)
        if adjust_value:
            raise FreeStockDBBarProviderError(
                "free-stockdb 1m provider only supports unadjusted raw bars."
            )

        db_symbol = self._to_free_stockdb_symbol(symbol)
        start_str = self._to_compact_datetime(start, end_of_day=False)
        end_str = self._to_compact_datetime(end, end_of_day=True)

        if start_str > end_str:
            raise FreeStockDBBarProviderError(
                f"start {start_str} is after end {end_str}."
            )

        params = {
            "cmd": "vals",
            "t": "分钟k",
            "k1": f"key:{db_symbol}",
            "k2": f"fwd:{start_str},{end_str}",
        }

        try:
            response = self.session.get(self._base_url, params=params, timeout=self.timeout_seconds)
            response.raise_for_status()
        except requests.exceptions.ConnectionError as exc:
            raise FreeStockDBUnavailableError(
                f"free-stockdb service unavailable at {self._base_url}: {exc}"
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise FreeStockDBUnavailableError(
                f"free-stockdb request timed out: {exc}"
            ) from exc
        except requests.exceptions.HTTPError as exc:
            raise FreeStockDBQueryError(f"HTTP error from free-stockdb: {exc}") from exc
        except requests.exceptions.RequestException as exc:
            raise FreeStockDBQueryError(f"Request failed: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise FreeStockDBResponseError(f"Response is not valid JSON: {exc}") from exc

        records = self._extract_records(payload)
        if not records:
            return pd.DataFrame(columns=BAR_OUTPUT_COLUMNS)

        df = pd.DataFrame(records)
        return self._normalize_raw_dataframe(df, request=BarRequest(
            symbol=str(symbol), frequency=frequency, start=start, end=end, adjust=adjust
        ))

    def _extract_records(self, payload):
        if isinstance(payload, list):
            if not payload:
                return []
            first_item = payload[0]
            if isinstance(first_item, dict):
                return payload
            if isinstance(first_item, list) and len(first_item) == 2:
                key, value = first_item
                if not isinstance(value, dict):
                    raise FreeStockDBResponseError(
                        f"Expected dict value in key-value pair, got {type(value).__name__}."
                    )
                if "date" not in value:
                    date_from_key = self._extract_date_from_key(key)
                    if date_from_key is not None:
                        value["date"] = date_from_key
                if "date" not in value:
                    raise FreeStockDBResponseError(
                        "Missing date field in value and cannot extract from key."
                    )
                return [value]
            raise FreeStockDBResponseError(f"Unsupported list structure: {payload[:1]}")
        if isinstance(payload, dict):
            data = payload.get("data")
            if isinstance(data, list):
                return data
            raise FreeStockDBResponseError("Top-level dict must contain data list.")
        raise FreeStockDBResponseError(f"Unsupported response type: {type(payload).__name__}")

    @staticmethod
    def _extract_date_from_key(key):
        if not isinstance(key, str):
            return None
        parts = key.split(":")
        if not parts:
            return None
        last_part = parts[-1]
        if re.fullmatch(r"\d{14}", last_part):
            return int(last_part)
        return None

    def _normalize_raw_dataframe(self, df, request):
        if df.empty:
            return pd.DataFrame(columns=BAR_OUTPUT_COLUMNS)

        date_col = self._find_column(df, self._DATE_COLUMNS)
        open_col = self._find_column(df, self._OPEN_COLUMNS)
        high_col = self._find_column(df, self._HIGH_COLUMNS)
        low_col = self._find_column(df, self._LOW_COLUMNS)
        close_col = self._find_column(df, self._CLOSE_COLUMNS)
        volume_col = self._find_column(df, self._VOLUME_COLUMNS)
        amount_col = self._find_column(df, self._AMOUNT_COLUMNS, required=False)

        if not all([date_col, open_col, high_col, low_col, close_col, volume_col]):
            missing = []
            if not date_col:
                missing.append("datetime")
            if not open_col:
                missing.append("open")
            if not high_col:
                missing.append("high")
            if not low_col:
                missing.append("low")
            if not close_col:
                missing.append("close")
            if not volume_col:
                missing.append("volume")
            raise FreeStockDBSchemaError(f"Missing required columns: {missing}")

        rename_map = {
            date_col: "datetime",
            open_col: "open",
            high_col: "high",
            low_col: "low",
            close_col: "close",
            volume_col: "volume",
        }
        if amount_col:
            rename_map[amount_col] = "amount"

        df = df.rename(columns=rename_map)
        df["datetime"] = self._parse_datetime(df["datetime"])
        df["symbol"] = request.symbol
        df["source"] = self.name

        # Keep only standard bar output columns
        df = df[[col for col in BAR_OUTPUT_COLUMNS if col in df.columns]]

        if "amount" not in df.columns or df["amount"].isna().all():
            df["amount"] = pd.NA

        for col in ("open", "high", "low", "close", "volume", "amount"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df["volume"] = df["volume"] * self.volume_multiplier

        invalid_open = df["open"].isna() | (df["open"] <= 0)
        invalid_high = df["high"].isna() | (df["high"] <= 0)
        invalid_low = df["low"].isna() | (df["low"] <= 0)
        invalid_close = df["close"].isna() | (df["close"] <= 0)

        if any([invalid_open.any(), invalid_high.any(), invalid_low.any(), invalid_close.any()]):
            raise FreeStockDBSchemaError("OHLC values must be positive and non-null.")

        invalid_volume = df["volume"] < 0
        if invalid_volume.any():
            raise FreeStockDBSchemaError("Volume cannot be negative.")

        invalid_amount = df["amount"] < 0
        if invalid_amount.any():
            raise FreeStockDBSchemaError("Amount cannot be negative.")

        invalid_ohlc = (
            (df["high"] < df["low"])
            | (df["high"] < df["open"])
            | (df["high"] < df["close"])
            | (df["low"] > df["open"])
            | (df["low"] > df["close"])
        )
        if invalid_ohlc.any():
            raise FreeStockDBSchemaError(
                "OHLC relationships invalid: high must >= low, open, close; low must <= open, close."
            )

        if df["datetime"].duplicated().any():
            raise FreeStockDBSchemaError("Duplicate datetime values detected.")

        df = df.sort_values("datetime").reset_index(drop=True)

        return validate_and_normalize_bar_dataframe(
            df, request=request, source=self.name, output_columns=BAR_OUTPUT_COLUMNS
        )

    def _parse_datetime(self, series):
        parsed = pd.to_datetime(series, errors="coerce", format="mixed")
        mask = series.astype(str).str.match(r"^\d{14}$")
        if mask.any():
            parsed[mask] = pd.to_datetime(
                series[mask].astype(str), format="%Y%m%d%H%M%S", errors="coerce"
            )
        if parsed.isna().any():
            bad_count = int(parsed.isna().sum())
            raise FreeStockDBSchemaError(f"Failed to parse {bad_count} datetime values.")
        return parsed

    def _find_column(self, df, candidates, required=True):
        existing = {str(col).strip(): col for col in df.columns}
        for candidate in candidates:
            if candidate in existing:
                return existing[candidate]
        lower_existing = {str(col).strip().lower(): col for col in df.columns}
        for candidate in candidates:
            key = candidate.strip().lower()
            if key in lower_existing:
                return lower_existing[key]
        return None

    def _to_free_stockdb_symbol(self, symbol):
        text = str(symbol).strip()
        text = re.sub(r"\.(SZ|SH|BJ)$", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^(SZ|SH|BJ)\.", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^(sz|sh|bj)", "", text, flags=re.IGNORECASE)
        if not re.fullmatch(r"\d{6}", text):
            raise FreeStockDBBarProviderError(
                f"Cannot convert symbol={symbol!r} to free-stockdb 6-digit code."
            )
        return text

    @staticmethod
    def _to_compact_datetime(value, *, end_of_day=False):
        if value is None:
            raise FreeStockDBBarProviderError("start/end cannot be None.")
        parsed = pd.to_datetime(value, errors="coerce")
        if pd.isna(parsed):
            raise FreeStockDBBarProviderError(f"Cannot parse datetime: {value!r}")
        timestamp = pd.Timestamp(parsed)
        if end_of_day and timestamp.time() == pd.Timestamp("00:00:00").time():
            timestamp = timestamp.normalize() + pd.Timedelta(hours=23, minutes=59, seconds=59)
        return timestamp.strftime("%Y%m%d%H%M%S")

    @staticmethod
    def _normalize_adjust(adjust):
        if adjust is None:
            return ""
        text = str(adjust).strip().lower()
        if text in {"", "none", "raw", "no", "unadjusted"}:
            return ""
        if text in {"qfq", "front", "forward"}:
            return "qfq"
        if text in {"hfq", "back", "backward"}:
            return "hfq"
        return text
