#!/usr/bin/env python3
"""Read-only delivered-signal evaluation. Daily closes, frozen alert price.

A supplied exchange calendar defines the exact completed T+N sessions.
The legacy observed-bar fallback is for offline fixtures only. Live retrieval
uses one bounded Yahoo Finance batch with dividends and splits included.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from history_store import validate_history_snapshot

REPORTS_DIR = REPO_ROOT / "reports" / "performance"
ET_ZONE = ZoneInfo("America/New_York")
HORIZONS = (1, 3, 5, 10, 20)
TARGETS = ((3.0, "plus_3"), (5.0, "plus_5"))
CSV_FIELDS = [
    "symbol", "alerted_at_utc", "signal_trading_date", "signal_price",
    "ex_date", "dividend_yield_pct", "source_quality_flags",
    "t1_date", "t1_return_pct", "t3_date", "t3_return_pct",
    "t5_date", "t5_return_pct", "t10_date", "t10_return_pct",
    "t20_date", "t20_return_pct", "max_drawdown_pct_t20",
    "first_plus_3_date", "trading_days_to_plus_3", "plus_3_status",
    "first_plus_5_date", "trading_days_to_plus_5", "plus_5_status",
    "dividend_adjusted_t20_return_pct", "spy_t20_return_pct",
    "excess_t20_return_pct", "spy_dividend_adjusted_t20_return_pct",
    "excess_dividend_adjusted_t20_return_pct", "evaluation_status", "notes",
]


def _clean_index(series):
    if series is None:
        return None
    s = series.copy()
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s.sort_index()


def _prices(series, as_of=None):
    s = _clean_index(series)
    if s is None:
        return None
    if as_of is not None:
        s = s[s.index <= pd.Timestamp(as_of)]
    if not s.index.is_unique:
        return None
    s = pd.to_numeric(s, errors="coerce")
    return s.where(s.map(lambda x: math.isfinite(x) and x > 0))


def _median(values):
    vals = sorted(v for v in values if v is not None and math.isfinite(v))
    if not vals:
        return None
    mid = len(vals) // 2
    return round(vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2, 4)


def mature_calendar_days(n_trading_days):
    return math.ceil(n_trading_days * 7 / 5) + 7


def alerted_at_to_et_date(alerted_at_iso):
    try:
        dt = datetime.fromisoformat(alerted_at_iso)
        if dt.utcoffset() is None:
            return None
        return dt.astimezone(ET_ZONE).date()
    except (TypeError, ValueError):
        return None


def signal_trading_date(price_series, et_date):
    s = _prices(price_series, et_date)
    if s is None or s.empty or et_date is None:
        return None
    return s.index[-1].date()


def sessions_after(price_series, base_date):
    s = _prices(price_series)
    if s is None or base_date is None:
        return pd.Series(dtype=float)
    return s[s.index > pd.Timestamp(base_date)]


def horizon_close(price_series, base_date, n):
    after = sessions_after(price_series, base_date)
    if len(after) < n or after.iloc[:n].isna().any():
        return None, None
    return after.index[n - 1].date(), float(after.iloc[n - 1])


def resolve_checkpoint_status(price_series, base_date, n, as_of):
    if base_date is None:
        return "ERROR"
    after = sessions_after(_prices(price_series, as_of), base_date)
    if after.iloc[:n].isna().any():
        return "ERROR"
    if len(after) >= n:
        return "OK"
    return "PENDING" if (as_of - base_date).days < mature_calendar_days(n) else "ERROR"


def pct_return(base_price, close_price):
    if base_price is None or close_price is None:
        return None
    if not all(math.isfinite(x) and x > 0 for x in (base_price, close_price)):
        return None
    return round((close_price / base_price - 1) * 100, 4)


def first_target_hit(price_series, base_date, base_price, target_pct, as_of, max_sessions=20):
    after = sessions_after(_prices(price_series, as_of), base_date)
    if base_date is None or not base_price or not math.isfinite(base_price) or base_price <= 0:
        return None, None, "ERROR"
    for i, (ts, close) in enumerate(after.iloc[:max_sessions].items(), 1):
        if pd.isna(close):
            return None, None, "ERROR"
        if close >= base_price * (1 + target_pct / 100):
            return ts.date(), i, "OK"
    status = resolve_checkpoint_status(price_series, base_date, max_sessions, as_of)
    return None, None, "NOT_REACHED_T20" if status == "OK" else status


def max_drawdown_pct(price_series, base_date, base_price, max_sessions=20):
    window = sessions_after(price_series, base_date).iloc[:max_sessions]
    if window.empty or window.isna().any() or not base_price or base_price <= 0:
        return None
    return min(0.0, pct_return(base_price, float(window.min())))


def dividend_cash_in_window(dividends_series, start_date, end_date):
    if dividends_series is None or end_date is None:
        return None
    s = _clean_index(dividends_series)
    s = pd.to_numeric(s[(s.index > pd.Timestamp(start_date)) &
                        (s.index <= pd.Timestamp(end_date))], errors="coerce")
    if s.isna().any() or any(not math.isfinite(x) or x < 0 for x in s):
        return None
    if any(group.nunique() != 1 for _, group in s.groupby(level=0)):
        return None
    return float(s.groupby(level=0).first().sum())


def _flags(entry):
    return ["SOURCE_DATA_QUALITY_WARNING"] if entry.get("dividend_yield_pct") in (None, 0.0) else []


def _blank_row(entry, evaluation_status, reason):
    row = {field: None for field in CSV_FIELDS}
    row.update(symbol=entry.get("symbol"), alerted_at_utc=entry.get("alerted_at"),
               ex_date=entry.get("ex_date"), dividend_yield_pct=entry.get("dividend_yield_pct"),
               signal_price=entry.get("price"), source_quality_flags=";".join(_flags(entry)),
               evaluation_status=evaluation_status, notes=reason, _t20_status=evaluation_status)
    return row


def _calendar_index(sessions, as_of):
    idx = pd.DatetimeIndex(sessions).normalize()
    if idx.tz is not None or not idx.is_unique or not idx.is_monotonic_increasing:
        raise ValueError("Calendar must contain unique sorted timezone-free session dates")
    return idx[idx <= pd.Timestamp(as_of)]


def evaluate_signal(entry, price_series, spy_series, dividends_series,
                    dividends_fetched, as_of, *, sessions=None, spy_dividends=None,
                    quality_block=None):
    if quality_block:
        return _blank_row(entry, "ERROR", quality_block)
    price = entry.get("price")
    et_date = alerted_at_to_et_date(entry.get("alerted_at"))
    if et_date is None or not isinstance(price, (float, int)) or not math.isfinite(price) or price <= 0:
        return _blank_row(entry, "ERROR", "invalid_signal")
    if et_date > as_of:
        return _blank_row(entry, "PENDING", "alert_after_cutoff")
    stock = _prices(price_series, as_of)
    if stock is None or stock.empty or not stock.notna().any():
        return _blank_row(entry, "ERROR", "price_data_unavailable")
    if sessions is None:
        base_date = signal_trading_date(stock, et_date)
        if base_date is None:
            return _blank_row(entry, "ERROR", "no_trading_session_on_or_before_alert")
        window = sessions_after(stock, base_date).iloc[:20]
    else:
        calendar = _calendar_index(sessions, as_of)
        anchors = calendar[calendar <= pd.Timestamp(et_date)]
        if anchors.empty:
            return _blank_row(entry, "ERROR", "calendar_anchor_unavailable")
        base_date = anchors[-1].date()
        if pd.Timestamp(base_date) not in stock.index or pd.isna(stock.loc[pd.Timestamp(base_date)]):
            return _blank_row(entry, "ERROR", "anchor_bar_missing")
        window = stock.reindex(calendar[calendar > pd.Timestamp(base_date)][:20])
    row = _blank_row(entry, "PENDING", "")
    row["signal_trading_date"] = str(base_date)
    flags = _flags(entry)
    notes = []
    if base_date != et_date:
        flags.append("NON_SESSION_ALERT")
        notes.append("prior_session_anchor")
    row["source_quality_flags"] = ";".join(flags)

    def checkpoint(n):
        partial = window.iloc[:n]
        if partial.isna().any():
            return "ERROR"
        if len(partial) >= n:
            return "OK"
        if sessions is not None:
            return "PENDING"
        return resolve_checkpoint_status(stock, base_date, n, as_of)

    statuses = []
    for n in HORIZONS:
        status = checkpoint(n)
        statuses.append(status)
        if status == "OK":
            row[f"t{n}_date"] = str(window.index[n - 1].date())
            row[f"t{n}_return_pct"] = pct_return(price, float(window.iloc[n - 1]))
    t20 = statuses[-1]
    row["_t20_status"] = t20

    for target, label in TARGETS:
        status = "NOT_REACHED_T20" if t20 == "OK" else t20
        for i, (ts, close) in enumerate(window.items(), 1):
            if pd.isna(close):
                status = "ERROR"
                break
            if close >= price * (1 + target / 100):
                row[f"first_{label}_date"] = str(ts.date())
                row[f"trading_days_to_{label}"] = i
                status = "OK"
                break
        row[f"{label}_status"] = status

    if t20 == "OK":
        end = window.index[-1].date()
        row["max_drawdown_pct_t20"] = min(0.0, pct_return(price, float(window.min())))
        div = dividend_cash_in_window(dividends_series, base_date, end) if dividends_fetched else None
        if div is None:
            notes.append("dividend_data_unavailable_or_conflicting")
            if not dividends_fetched:
                notes.append("dividend_data_unavailable")
        else:
            row["dividend_adjusted_t20_return_pct"] = round(row["t20_return_pct"] + div / price * 100, 4)

        spy = _prices(spy_series, as_of)
        start_ts, end_ts = pd.Timestamp(base_date), pd.Timestamp(end)
        if (spy is not None and start_ts in spy.index and end_ts in spy.index
                and pd.notna(spy.loc[start_ts]) and pd.notna(spy.loc[end_ts])):
            sp = float(spy.loc[start_ts])
            row["spy_t20_return_pct"] = pct_return(sp, float(spy.loc[end_ts]))
            row["excess_t20_return_pct"] = round(row["t20_return_pct"] - row["spy_t20_return_pct"], 4)
            sd = dividend_cash_in_window(spy_dividends, base_date, end)
            if sd is not None:
                row["spy_dividend_adjusted_t20_return_pct"] = round(row["spy_t20_return_pct"] + sd / sp * 100, 4)
                if row["dividend_adjusted_t20_return_pct"] is not None:
                    row["excess_dividend_adjusted_t20_return_pct"] = round(
                        row["dividend_adjusted_t20_return_pct"] - row["spy_dividend_adjusted_t20_return_pct"], 4)
        else:
            notes.append("spy_data_unavailable")
    if t20 == "ERROR":
        notes.append("data_gap_detected")
    row["evaluation_status"] = t20
    row["notes"] = ";".join(notes)
    return row


def load_history_readonly(path):
    return validate_history_snapshot(json.loads(Path(path).read_text(encoding="utf-8")))


def fetch_market_bundle(symbols, start, end):
    """One bounded batch invocation; no explicit retry/fallback. Raw cache retained."""
    tickers = sorted(set(symbols) | {"SPY"})
    frame = yf.download(tickers, start=str(start), end=str(end + timedelta(days=1)),
                        auto_adjust=False, actions=True, progress=False, threads=4,
                        timeout=15, group_by="column")
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("Market provider returned no dataframe")
    prices, dividends, splits, lows, highs = {}, {}, {}, {}, {}
    for symbol in tickers:
        def col(name):
            try:
                s = frame[(name, symbol)] if isinstance(frame.columns, pd.MultiIndex) else frame[name]
                return s if isinstance(s, pd.Series) and s.notna().any() else None
            except KeyError:
                return None
        close = col("Close")
        if close is None:
            continue
        prices[symbol] = close
        valid = close.notna()
        for name, target in (("Dividends", dividends), ("Stock Splits", splits),
                             ("Low", lows), ("High", highs)):
            s = col(name)
            if s is not None:
                target[symbol] = s.loc[valid]
    return frame, prices, dividends, splits, lows, highs


def fetch_market_data(symbols, end):
    _, prices, _, _, _, _ = fetch_market_bundle(symbols, end - timedelta(days=730), end)
    return prices, set(prices), (set(symbols) | {"SPY"}) - set(prices)


def build_summary(rows):
    mature = [r for r in rows if r.get("_t20_status") == "OK" and r.get("t20_return_pct") is not None]
    pending = [r for r in rows if r.get("_t20_status") == "PENDING"]
    errors = [r for r in rows if r not in mature and r not in pending]
    def vals(rs, field):
        return [r[field] for r in rs if r.get(field) is not None]
    def rate(n, d):
        return round(n / d * 100, 2) if d else None
    h3 = [r for r in mature if r["plus_3_status"] == "OK"]
    h5 = [r for r in mature if r["plus_5_status"] == "OK"]
    positive = sum(r["t20_return_pct"] > 0 for r in mature)
    drawdowns = vals(mature, "max_drawdown_pct_t20")
    total = vals(mature, "dividend_adjusted_t20_return_pct")
    excess = vals(mature, "excess_t20_return_pct")
    total_excess = vals(mature, "excess_dividend_adjusted_t20_return_pct")
    return {
        "total_delivered_signals": len(rows),
        "mature_t20_count": len(mature),
        "pending_t20_count": len(pending),
        "error_t20_count": len(errors),
        "plus_3_hit_count": len(h3),
        "plus_3_hit_rate_pct": rate(len(h3), len(mature)),
        "plus_5_hit_count": len(h5),
        "plus_5_hit_rate_pct": rate(len(h5), len(mature)),
        "median_days_to_plus_3": _median(vals(h3, "trading_days_to_plus_3")),
        "median_days_to_plus_5": _median(vals(h5, "trading_days_to_plus_5")),
        "median_max_drawdown_pct": _median(drawdowns),
        "worst_max_drawdown_pct": min(drawdowns) if drawdowns else None,
        "t20_positive_count": positive,
        "t20_win_rate_pct": rate(positive, len(mature)),
        "median_t20_return_pct": _median(vals(mature, "t20_return_pct")),
        "dividend_adjusted_coverage": len(total),
        "median_t20_dividend_adjusted_return_pct": _median(total),
        "benchmark_coverage": len(excess),
        "median_spy_t20_return_pct": _median(vals(mature, "spy_t20_return_pct")),
        "median_excess_t20_return_pct": _median(excess),
        "beat_spy_count": sum(v > 0 for v in excess),
        "total_return_benchmark_coverage": len(total_excess),
        "median_excess_dividend_adjusted_t20_return_pct": _median(total_excess),
        "symbols_pending": sorted(r["symbol"] for r in pending),
        "symbols_with_errors": sorted(r["symbol"] for r in errors),
        "symbols_with_data_quality_warnings": sorted({r["symbol"] for r in rows if r.get("source_quality_flags")}),
    }


def evaluate_history(history, price_data, dividends_data, as_of, *, sessions=None, quality_blocks=None):
    blocks = quality_blocks or {}
    rows = []
    for entry in history.values():
        sym = entry.get("symbol")
        rows.append(evaluate_signal(entry, price_data.get(sym), price_data.get("SPY"),
                    dividends_data.get(sym), sym in dividends_data, as_of, sessions=sessions,
                    spy_dividends=dividends_data.get("SPY"), quality_block=blocks.get(sym)))
    return sorted(rows, key=lambda r: (r.get("symbol") or "", r.get("alerted_at_utc") or ""))


def price_basis_blocks(history, splits, lows, highs, sessions, as_of):
    """Do not combine a stored historical alert with an unverified split basis.

    Yahoo historical closes may reflect splits. Reject post-alert split events,
    unknown corporate-action coverage, and normal-session alert prices outside
    the observed day range (0.5% tolerance). No invented repairs.
    """
    calendar = _calendar_index(sessions, as_of)
    blocks = {}
    for entry in history.values():
        sym = entry["symbol"]
        day = alerted_at_to_et_date(entry["alerted_at"])
        if day is None:
            continue
        s = _clean_index(splits.get(sym))
        if s is None:
            blocks[sym] = "split_coverage_unavailable"
            continue
        relevant = s[(s.index >= pd.Timestamp(day)) & (s.index <= pd.Timestamp(as_of))]
        if relevant.empty or relevant.isna().any() or (relevant != 0).any():
            blocks[sym] = "split_basis_unverified"
            continue
        alert = datetime.fromisoformat(entry["alerted_at"]).astimezone(ET_ZONE)
        if pd.Timestamp(day) not in calendar or not (9 * 60 + 30 <= alert.hour * 60 + alert.minute < 16 * 60):
            continue
        lo, hi = _prices(lows.get(sym), as_of), _prices(highs.get(sym), as_of)
        t = pd.Timestamp(day)
        if lo is None or hi is None or t not in lo.index or t not in hi.index or pd.isna(lo.loc[t]) or pd.isna(hi.loc[t]):
            blocks[sym] = "alert_range_unavailable"
            continue
        if not lo.loc[t] * .995 <= entry["price"] <= hi.loc[t] * 1.005:
            blocks[sym] = "alert_price_outside_observed_range"
    return blocks


def run(history_path, out_dir=REPORTS_DIR, as_of=None, price_data=None, dividends_data=None, *, sessions=None):
    as_of = as_of or date.today() - timedelta(days=1)
    history = load_history_readonly(history_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    quality_blocks = {}
    if price_data is None:
        if sessions is None:
            raise ValueError("Live evaluation requires explicit exchange session calendar")
        if (out_dir / "market_data_raw.csv").exists():
            raise FileExistsError("Raw market evidence already exists; do not refetch")
        start = min(alerted_at_to_et_date(e["alerted_at"]) for e in history.values()) - timedelta(days=7)
        frame, price_data, dividends_data, splits, lows, highs = fetch_market_bundle(
            [e["symbol"] for e in history.values()], start, as_of)
        frame.to_csv(out_dir / "market_data_raw.csv")
        quality_blocks = price_basis_blocks(history, splits, lows, highs, sessions, as_of)
    rows = evaluate_history(history, price_data, dividends_data or {}, as_of,
                            sessions=sessions, quality_blocks=quality_blocks)
    summary = build_summary(rows)
    summary["as_of_completed_session"] = str(as_of)
    summary["calendar_policy"] = "explicit_exchange_sessions" if sessions is not None else "observed_bars_fixture"
    csv_path = out_dir / "dqp_signal_performance.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    summary_path = out_dir / "dqp_performance_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return rows, summary, csv_path, summary_path


def print_console_summary(summary):
    print(json.dumps(summary, indent=2, allow_nan=False))


def main():
    parser = argparse.ArgumentParser(description="DQP forward-performance evaluator (read-only)")
    parser.add_argument("--history-path", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--as-of", required=True, help="Last completed US session date")
    parser.add_argument("--calendar-json", required=True, help="Verified exchange session date list")
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of)
    sessions = json.loads(Path(args.calendar_json).read_text(encoding="utf-8"))
    if as_of >= datetime.now(ET_ZONE).date():
        raise ValueError("Use a completed prior US session, never today's partial bar")
    if str(as_of) not in sessions:
        raise ValueError("Cutoff must be a session in the supplied calendar")
    _, summary, _, _ = run(args.history_path, Path(args.out_dir), as_of=as_of, sessions=sessions)
    print_console_summary(summary)


if __name__ == "__main__":
    main()
