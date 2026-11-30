#!/usr/bin/env python3
"""Offline swing-trade replay over the existing DQP evaluation and cached bars.

Research only: never submits orders, monitors live prices, changes history, or
downloads market data. A daily high/low touch is not a verified execution.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import mean, median
from typing import Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.dqp_performance_evaluator import alerted_at_to_et_date, load_history_readonly

HORIZON = 20
DEFAULT_COST_PCT = 0.2
NOTIONAL = 1000.0


@dataclass(frozen=True)
class Scenario:
    name: str
    target_pct: Optional[float]
    stop_pct: Optional[float]

    def __post_init__(self):
        if not self.name:
            raise ValueError("Scenario name required")
        for value in (self.target_pct, self.stop_pct):
            if value is not None and (not math.isfinite(value) or not 0 < value < 100):
                raise ValueError("Target and stop must be finite positive percentages below 100")


SCENARIOS = (
    Scenario("hold20", None, None),
    Scenario("target3", 3., None),
    Scenario("target5", 5., None),
    Scenario("target3_stop3", 3., 3.),
    Scenario("target3_stop5", 3., 5.),
    Scenario("target5_stop3", 5., 3.),
    Scenario("target5_stop5", 5., 5.),
)

FIELDS = (
    "scenario", "symbol", "alerted_at_utc", "signal_trading_date", "entry_price",
    "maturity", "status", "source_quality_flags", "target_pct", "stop_pct",
    "target_price", "stop_price", "completed_sessions_available",
    "holding_sessions", "first_target_touch_date", "first_stop_touch_date",
    "exit_date", "exit_reason", "exit_price", "observed_open", "observed_high",
    "observed_low", "observed_close", "bar_target_touched", "bar_stop_touched",
    "ambiguous_bar", "last_observed_date", "last_observed_close",
    "mark_price_return_pct", "price_return_pct", "dividend_cash_per_share",
    "gross_total_return_pct", "cost_pct", "net_return_pct", "net_pnl_per_1000",
    "spy_total_return_pct", "net_excess_vs_spy_pct", "notes",
)


def _number(value, *, positive=False):
    try:
        x = float(value)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(x) or (positive and x <= 0):
        return None
    return x


def _rounded(x):
    return round(float(x), 6) if x is not None else None


def _calendar(sessions, cutoff):
    idx = pd.DatetimeIndex(sessions).normalize()
    if idx.tz is not None or not idx.is_unique or not idx.is_monotonic_increasing:
        raise ValueError("Calendar must be unique, sorted and timezone-free")
    if pd.Timestamp(cutoff) not in idx:
        raise ValueError("Cutoff must be a completed session in the supplied calendar")
    return idx[idx <= pd.Timestamp(cutoff)]


def _frame(frame):
    if frame is None:
        return None
    result = frame.copy()
    idx = pd.DatetimeIndex(result.index)
    if idx.tz is not None or not idx.is_unique:
        raise ValueError("Cached bars must have unique timezone-free dates")
    if not idx.equals(idx.normalize()) or not result.columns.is_unique:
        raise ValueError("Cached bars require daily session dates and unique columns")
    result.index = idx
    return result.sort_index()


def _bar(frame, day):
    if frame is None or day not in frame.index:
        return None
    row = frame.loc[day]
    o, h, l, c = (_number(row.get(k), positive=True) for k in ("Open", "High", "Low", "Close"))
    if any(v is None for v in (o, h, l, c)):
        return None
    if l > min(o, c) or h < max(o, c) or l > h:
        return None
    return o, h, l, c


def _cash(frame, dates):
    if frame is None or "Dividends" not in frame:
        return None
    values = [_number(v) for v in frame["Dividends"].reindex(dates)]
    if any(v is None or v < 0 for v in values):
        return None
    return sum(values)


def _split_safe(frame, day):
    if frame is None or "Stock Splits" not in frame or day not in frame.index:
        return False
    return _number(frame.loc[day, "Stock Splits"]) == 0


def _benchmark(spy, anchor, dates):
    if spy is None or "Close" not in spy or anchor not in spy.index:
        return None
    start = _number(spy.loc[anchor, "Close"], positive=True)
    end = _number(spy["Close"].get(dates[-1]), positive=True)
    cash = _cash(spy, dates)
    if start is None or end is None or cash is None:
        return None
    if not all(_split_safe(spy, d) for d in dates):
        return None
    return (end + cash - start) / start * 100


def simulate_trade(entry, baseline, bars, spy, sessions, as_of, scenario,
                   *, cost_pct=DEFAULT_COST_PCT):
    """Model a long position at the stored alert price; activate exits on T+1.

    A gap through a stop fills at the worse opening price. A target fills at
    its limit, including an opening gap above it. With an open between levels,
    simultaneous high/low touches are ambiguous and stop-first. Do not assign
    an exact intraday timestamp or assume a daily high was an executable fill.
    """
    if not math.isfinite(cost_pct) or not 0 <= cost_pct < 100:
        raise ValueError("Cost must be a nonnegative finite percentage below 100")
    row = dict.fromkeys(FIELDS)
    price = _number(entry.get("price"), positive=True)
    row.update(scenario=scenario.name, symbol=entry.get("symbol"),
               alerted_at_utc=entry.get("alerted_at"), entry_price=price,
               signal_trading_date=baseline.get("signal_trading_date"),
               maturity=baseline.get("evaluation_status"), status="DATA_ERROR",
               source_quality_flags=baseline.get("source_quality_flags") or "",
               target_pct=scenario.target_pct, stop_pct=scenario.stop_pct,
               cost_pct=cost_pct, ambiguous_bar=False,
               notes=baseline.get("notes") or "")
    if row["maturity"] == "ERROR":
        row["status"] = "EXCLUDED"
        return row

    def note(message):
        row["notes"] = ";".join(filter(None, (row["notes"], message)))

    if row["maturity"] not in ("OK", "PENDING") or price is None:
        note("invalid_baseline_or_entry")
        return row
    et_date = alerted_at_to_et_date(entry.get("alerted_at"))
    calendar = _calendar(sessions, as_of)
    if et_date is None or et_date > as_of:
        note("invalid_alert_date")
        return row
    anchors = calendar[calendar <= pd.Timestamp(et_date)]
    if anchors.empty:
        note("anchor_unavailable")
        return row
    anchor = anchors[-1]
    if str(anchor.date()) != row["signal_trading_date"]:
        note("baseline_anchor_mismatch")
        return row
    dates = calendar[calendar > anchor][:HORIZON]
    row["completed_sessions_available"] = len(dates)
    if (row["maturity"] == "OK") != (len(dates) == HORIZON):
        note("baseline_maturity_mismatch")
        return row

    bars, spy = _frame(bars), _frame(spy)
    if _bar(bars, anchor) is None:
        note("anchor_bar_unavailable")
        return row
    target = price * (1 + scenario.target_pct / 100) if scenario.target_pct is not None else None
    stop = price * (1 - scenario.stop_pct / 100) if scenario.stop_pct is not None else None
    row.update(target_price=_rounded(target), stop_price=_rounded(stop))
    exit_price, reason = None, None
    for i, day in enumerate(dates, 1):
        values = _bar(bars, day)
        if values is None or not _split_safe(bars, day):
            note("missing_invalid_bar_or_split:" + str(day.date()))
            return row
        o, h, l, c = values
        row.update(holding_sessions=i, last_observed_date=str(day.date()),
                   last_observed_close=_rounded(c),
                   mark_price_return_pct=_rounded((c / price - 1) * 100))
        high_touch = target is not None and h >= target
        low_touch = stop is not None and l <= stop
        ambiguous = False
        # The opening print is ordered before the rest of the session.
        if stop is not None and o <= stop:
            exit_price, reason = o, "STOP_GAP"
        elif target is not None and o >= target:
            exit_price, reason = target, "TARGET_GAP"
        elif low_touch:
            exit_price, reason = stop, "STOP"
            ambiguous = bool(high_touch)
        elif high_touch:
            exit_price, reason = target, "TARGET"
        elif i == HORIZON:
            exit_price, reason = c, "TIME"
        else:
            continue

        exit_day = str(day.date())
        row.update(status="CLOSED", exit_date=exit_day, exit_reason=reason,
                   exit_price=_rounded(exit_price), observed_open=_rounded(o),
                   observed_high=_rounded(h), observed_low=_rounded(l),
                   observed_close=_rounded(c), bar_target_touched=bool(high_touch),
                   bar_stop_touched=bool(low_touch), ambiguous_bar=ambiguous,
                   mark_price_return_pct=None)
        if reason.startswith("TARGET"):
            row["first_target_touch_date"] = exit_day
        elif reason.startswith("STOP"):
            row["first_stop_touch_date"] = exit_day
        if ambiguous:
            note("both_levels_touched_order_unknown_stop_first")
        held = dates[:i]
        price_return = (exit_price / price - 1) * 100
        cash = _cash(bars, held)
        row["price_return_pct"] = _rounded(price_return)
        row["dividend_cash_per_share"] = _rounded(cash)
        if cash is not None:
            gross = price_return + cash / price * 100
            net = gross - cost_pct
            row.update(gross_total_return_pct=_rounded(gross), net_return_pct=_rounded(net),
                       net_pnl_per_1000=_rounded(NOTIONAL * net / 100))
        else:
            note("dividend_coverage_unknown")
        benchmark = _benchmark(spy, anchor, held)
        row["spy_total_return_pct"] = _rounded(benchmark)
        if benchmark is not None and row["net_return_pct"] is not None:
            row["net_excess_vs_spy_pct"] = _rounded(net - benchmark)
        elif benchmark is None:
            note("benchmark_unavailable")
        return row

    row["status"] = "OPEN"
    row["holding_sessions"] = len(dates)
    return row


def summarize(rows):
    mature = [r for r in rows if r["maturity"] == "OK"]
    closed = [r for r in mature if r["status"] == "CLOSED"]
    priced = [r for r in closed if r["net_return_pct"] is not None]
    pending = [r for r in rows if r["maturity"] == "PENDING"]
    def avg(rs, field):
        vals = [r[field] for r in rs if r[field] is not None]
        return _rounded(mean(vals)) if vals else None
    def rate(n, d):
        return _rounded(100 * n / d) if d else None
    wins = sum(r["net_return_pct"] > 0 for r in priced)
    losses = sum(r["net_return_pct"] < 0 for r in priced)
    gains = sum(r["net_return_pct"] for r in priced if r["net_return_pct"] > 0)
    loss = -sum(r["net_return_pct"] for r in priced if r["net_return_pct"] < 0)
    paired = [r for r in priced if r["net_excess_vs_spy_pct"] is not None]
    targets = [r for r in closed if r["exit_reason"].startswith("TARGET")]
    stops = [r for r in closed if r["exit_reason"].startswith("STOP")]
    return dict(
        records=len(rows), mature_eligible=len(mature), mature_closed=len(closed),
        mature_net_coverage=len(priced), mature_data_errors=sum(r["status"] == "DATA_ERROR" for r in mature),
        mature_unknown_net=len(closed) - len(priced), excluded=sum(r["status"] == "EXCLUDED" for r in rows),
        immature_closed=sum(r["status"] == "CLOSED" for r in pending),
        immature_open=sum(r["status"] == "OPEN" for r in pending),
        immature_data_errors=sum(r["status"] == "DATA_ERROR" for r in pending),
        target_exits=len(targets), stop_exits=len(stops),
        time_exits=sum(r["exit_reason"] == "TIME" for r in closed),
        ambiguous_exits=sum(r["ambiguous_bar"] for r in closed),
        target_exit_rate_pct=rate(len(targets), len(closed)),
        net_wins=wins, net_losses=losses, net_flat=len(priced) - wins - losses,
        net_win_rate_pct=rate(wins, len(priced)),
        mean_gross_total_return_pct=avg(priced, "gross_total_return_pct"),
        mean_net_return_pct=avg(priced, "net_return_pct"),
        median_net_return_pct=_rounded(median(r["net_return_pct"] for r in priced)) if priced else None,
        worst_net_return_pct=min((r["net_return_pct"] for r in priced), default=None),
        best_net_return_pct=max((r["net_return_pct"] for r in priced), default=None),
        mean_holding_sessions=avg(closed, "holding_sessions"),
        median_target_sessions=_rounded(median(r["holding_sessions"] for r in targets)) if targets else None,
        profit_factor=_rounded(gains / loss) if loss else None,
        benchmark_coverage=len(paired), mean_net_excess_vs_spy_pct=avg(paired, "net_excess_vs_spy_pct"),
    )


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(history_path, market_path, baseline_path, calendar_path, as_of, out_dir,
        *, cost_pct=DEFAULT_COST_PCT):
    """Replay cached inputs only. Never overwrite an existing report."""
    paths = {name: Path(path) for name, path in (
        ("history", history_path), ("market_bars", market_path),
        ("baseline_report", baseline_path), ("calendar", calendar_path))}
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError("Use a new report directory; existing evidence is immutable")
    hashes = {name: _sha(path) for name, path in paths.items()}
    history = load_history_readonly(paths["history"])
    with paths["baseline_report"].open(encoding="utf-8", newline="") as f:
        baseline_rows = list(csv.DictReader(f))
    baseline = {(r["symbol"], r["alerted_at_utc"]): r for r in baseline_rows}
    entries = {(r["symbol"], r["alerted_at"]): r for r in history.values()}
    if len(baseline) != len(baseline_rows) or len(entries) != len(history) or set(baseline) != set(entries):
        raise ValueError("Baseline/history identity mismatch or duplicate")
    sessions = _calendar(json.loads(paths["calendar"].read_text(encoding="utf-8")), as_of)
    raw = pd.read_csv(paths["market_bars"], header=[0, 1], index_col=0, parse_dates=True)
    raw = _frame(raw)
    if raw.columns.nlevels != 2:
        raise ValueError("Expected saved Yahoo field/ticker columns")
    frames = {s: raw.xs(s, axis=1, level=1) for s in set(raw.columns.get_level_values(1))}
    spy = frames.get("SPY")
    rows = []
    for key, entry in sorted(entries.items()):
        prior = baseline[key]
        if _number(prior.get("signal_price"), positive=True) != _number(entry.get("price"), positive=True):
            raise ValueError("Baseline frozen entry price mismatch: " + key[0])
        if prior["evaluation_status"] != "ERROR":
            et = alerted_at_to_et_date(entry["alerted_at"])
            anchor = sessions[sessions <= pd.Timestamp(et)][-1]
            dates = sessions[sessions > anchor][:HORIZON]
            if prior["evaluation_status"] == "OK" and (len(dates) != HORIZON or prior.get("t20_date") != str(dates[-1].date())):
                raise ValueError("Baseline cutoff mismatch: " + key[0])
            if prior["evaluation_status"] == "PENDING" and len(dates) == HORIZON:
                raise ValueError("Baseline pending status is stale: " + key[0])
        for scenario in SCENARIOS:
            rows.append(simulate_trade(entry, prior, frames.get(key[0]), spy,
                                       sessions, as_of, scenario, cost_pct=cost_pct))
    if {name: _sha(path) for name, path in paths.items()} != hashes:
        raise RuntimeError("Cached input changed during replay")
    result = dict(
        as_of_completed_session=str(as_of), horizon_sessions=HORIZON,
        cost_pct_assumed_round_trip_of_entry_notional=cost_pct,
        notional_per_trade=NOTIONAL, input_sha256=hashes,
        assumptions={
            "entry": "stored alert price; exits active on T+1; no same-day trades",
            "target": "daily high touch; fill at target; no favorable opening-gap credit",
            "stop": "daily low touch; worse opening gap fill; stop-first on unresolved double touch",
            "dividends": "cash on post-anchor ex-dates through exit day inclusive; no reinvestment",
            "benchmark": "SPY anchor and exit session closing prices plus cash dividends; approximate, no SPY costs",
            "sample": "mature closed net-covered trades only in aggregate; immature exits separate; excluded preserved",
            "costs": "fixed illustrative round-trip percentage of entry notional; taxes and actual fills unknown",
        },
        scenarios={s.name: summarize([r for r in rows if r["scenario"] == s.name]) for s in SCENARIOS},
    )
    out_dir.mkdir(parents=True, exist_ok=False)
    with (out_dir / "dqp_swing_lifecycle.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with (out_dir / "dqp_swing_summary.json").open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    return rows, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-path", required=True)
    parser.add_argument("--market-data", required=True)
    parser.add_argument("--evaluation-csv", required=True)
    parser.add_argument("--calendar-json", required=True)
    parser.add_argument("--as-of", required=True, help="Last completed session in cached evidence")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--cost-pct", type=float, default=DEFAULT_COST_PCT)
    args = parser.parse_args()
    _, summary = run(args.history_path, args.market_data, args.evaluation_csv,
                     args.calendar_json, date.fromisoformat(args.as_of), args.out_dir,
                     cost_pct=args.cost_pct)
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
