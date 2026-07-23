#!/usr/bin/env python3
"""Verify free-stockdb volume unit by comparing estimated_price across multipliers."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pandas as pd
import requests


def fetch_free_stockdb(symbol: str, trade_date: str, base_url: str = "http://127.0.0.1:7899") -> pd.DataFrame:
    """Fetch 1m bars from free-stockdb for a single symbol on a trade date."""
    td = trade_date.replace("-", "")
    start = td + "093000"
    end = td + "150000"
    code = symbol.split(".")[0] if "." in symbol else symbol

    params = {
        "cmd": "vals",
        "t": "分钟k",
        "k1": f"key:{code}",
        "k2": f"fwd:{start},{end}",
    }

    resp = requests.get(base_url, params=params, timeout=10)
    resp.raise_for_status()
    payload = resp.json()

    records = []
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, dict):
            records = payload
        elif isinstance(first, list) and len(first) == 2:
            _, value = first
            if isinstance(value, dict):
                records = [value]

    if not records:
        return pd.DataFrame(columns=["datetime", "volume", "amount", "close"])

    df = pd.DataFrame(records)
    if "date" in df.columns:
        df["datetime"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d%H%M%S", errors="coerce")
    else:
        df["datetime"] = pd.NaT
    df["symbol"] = symbol
    df["source"] = "free_stockdb"

    for col in ["open", "high", "low", "close", "volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df[["datetime", "volume", "amount", "close", "symbol", "source"]]


def verify_volume_multiplier(
    symbols: list[str],
    trade_date: str,
    base_url: str = "http://127.0.0.1:7899",
) -> None:
    """Compare estimated_price = amount / volume for multiplier=1 and multiplier=100."""
    print(f"Trade date: {trade_date}")
    print(f"Base URL: {base_url}")
    print("=" * 80)

    for symbol in symbols:
        print(f"\n--- {symbol} ---")
        try:
            df = fetch_free_stockdb(symbol, trade_date, base_url)
        except Exception as exc:
            print(f"  Fetch failed: {exc}")
            continue

        if df.empty:
            print("  No data returned.")
            continue

        close_price = df["close"].iloc[-1]
        total_volume_raw = df["volume"].sum()
        total_amount = df["amount"].sum()

        print(f"  Close price: {close_price:.2f}")
        print(f"  Total volume (raw): {total_volume_raw:,.0f}")
        print(f"  Total amount: {total_amount:,.2f}")

        # multiplier = 1
        est_price_m1 = total_amount / total_volume_raw if total_volume_raw > 0 else float("nan")
        print(f"  [multiplier=1]  estimated_price = amount/volume = {est_price_m1:.4f}")

        # multiplier = 100
        est_price_m100 = total_amount / (total_volume_raw * 100) if total_volume_raw > 0 else float("nan")
        print(f"  [multiplier=100] estimated_price = amount/(volume*100) = {est_price_m100:.4f}")

        # Determine which is closer to close price
        if not (pd.isna(est_price_m1) or pd.isna(est_price_m100)):
            err_m1 = abs(est_price_m1 - close_price) / close_price
            err_m100 = abs(est_price_m100 - close_price) / close_price
            print(f"  Relative error vs close: multiplier=1 -> {err_m1:.2%}, multiplier=100 -> {err_m100:.2%}")
            winner = "1" if err_m1 < err_m100 else "100"
            print(f"  => RECOMMENDED: FREE_STOCKDB_VOLUME_MULTIPLIER={winner}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify free-stockdb volume unit.")
    parser.add_argument("--trade-date", required=True, help="Trade date YYYY-MM-DD")
    parser.add_argument("--symbols", nargs="+", default=["000001.SZ", "600519.SH", "300750.SZ"],
                        help="Stock symbols to verify")
    parser.add_argument("--base-url", default=os.getenv("FREE_STOCKDB_BASE_URL", "http://127.0.0.1:7899"),
                        help="free-stockdb base URL")
    args = parser.parse_args()

    verify_volume_multiplier(args.symbols, args.trade_date, args.base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
