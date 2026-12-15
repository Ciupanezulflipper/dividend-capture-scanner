#!/usr/bin/env python3
"""Offline-only P1 tracking adapter. No network, scheduling or Telegram sends.

Existing evaluator owns the calculations. Accepted baseline rows are immutable.
State files are private, append-only snapshots; READY events are not deliveries.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import dqp_performance_evaluator as ev


def cutoff_date(value):
    d = date.fromisoformat(value)
    if d.isoformat() != value:
        raise ValueError("Noncanonical cutoff")
    return d


def identity(e):
    return (e["symbol"], e["alerted_at"], e["ex_date"])


def validate_history(history):
    ev.validate_history_snapshot(history)
    seen = set()
    for key, e in history.items():
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError("Invalid history key")
        if not isinstance(e.get("symbol"), str) or not e["symbol"]:
            raise ValueError("Invalid symbol")
        if ev.alerted_at_to_et_date(e.get("alerted_at")) is None:
            raise ValueError("Invalid alert timestamp")
        cutoff_date(e["ex_date"])
        p = e.get("price")
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or p <= 0:
            raise ValueError("Invalid frozen price")
        ident = identity(e)
        if ident in seen:
            raise ValueError("Duplicate signal identity")
        seen.add(ident)


def unchanged(previous, current):
    validate_history(current)
    for k, e in previous.items():
        if k not in current or e != current[k]:
            raise ValueError("Stored signal changed or disappeared: " + k)


def new_record(e):
    return {"entry": copy.deepcopy(e), "status": "ACTIVE", "result": None,
            "progress": None, "issue": None}


def milestone(state, key, label, day, days, disposition):
    cutoff_date(day)
    if not isinstance(days, int) or not 1 <= days <= 20:
        raise ValueError("Invalid milestone trading day")
    eid = key + ":" + label
    old = state["events"].get(eid)
    if old is not None:
        if old["session"] != day or old["trading_days"] != days:
            raise ValueError("Previously observed milestone changed: " + eid)
        return
    state["events"][eid] = {"signal_key": key, "kind": label, "session": day,
                            "trading_days": days, "disposition": disposition}


def targets(state, key, row, disposition):
    for _, label in ev.TARGETS:
        status = row.get(label + "_status")
        if status == "OK":
            milestone(state, key, label, row["first_" + label + "_date"],
                      int(row["trading_days_to_" + label]), disposition)
        elif status == "NOT_REACHED_T20" and key + ":" + label in state["events"]:
            raise ValueError("Previously observed target contradicted: " + key + ":" + label)


def seed_state(old, current, rows, cutoff, provenance):
    cutoff_date(cutoff)
    validate_history(old)
    unchanged(old, current)
    by_identity = {}
    for r in rows:
        ident = (r["symbol"], r["alerted_at_utc"], r["ex_date"])
        if ident in by_identity:
            raise ValueError("Duplicate baseline evaluation")
        by_identity[ident] = r
    if set(by_identity) != {identity(e) for e in old.values()}:
        raise ValueError("Baseline result/history mismatch")
    state = {"schema_version": 1, "as_of": cutoff,
             "baseline": copy.deepcopy(provenance), "last_inputs": None,
             "records": {}, "events": {}}
    for key, e in old.items():
        r = by_identity[identity(e)]
        if float(r["signal_price"]) != e["price"]:
            raise ValueError("Baseline frozen price mismatch")
        status = r["evaluation_status"]
        if status not in {"OK", "ERROR", "PENDING"}:
            raise ValueError("Unknown accepted baseline status")
        if status == "OK" and not r.get("t20_return_pct"):
            raise ValueError("Accepted completed record missing T20")
        rec = new_record(e)
        rec["status"] = {"OK": "FROZEN", "ERROR": "EXCLUDED", "PENDING": "ACTIVE"}[status]
        rec["result"] = copy.deepcopy(r)
        if status == "ERROR":
            rec["issue"] = "accepted_baseline_exclusion"
        state["records"][key] = rec
        if status == "PENDING":
            targets(state, key, r, "BASELINE")
    return reconcile(state, current)


def reconcile(state, current):
    if state.get("schema_version") != 1:
        raise ValueError("Unsupported state schema")
    previous = {k: v["entry"] for k, v in state["records"].items()}
    unchanged(previous, current)
    out = copy.deepcopy(state)
    for k, e in current.items():
        if k not in out["records"]:
            out["records"][k] = new_record(e)
    return out


def eligible(state, cutoff):
    d = cutoff_date(cutoff)
    if d < cutoff_date(state["as_of"]):
        raise ValueError("Cutoff regression")
    return [(k, r) for k, r in sorted(state["records"].items())
            if r["status"] == "ACTIVE"
            and ev.alerted_at_to_et_date(r["entry"]["alerted_at"]) <= d]


def plan(state, cutoff):
    active = eligible(state, cutoff)
    return {"as_of": cutoff, "active_keys": [k for k, _ in active],
            "symbols": sorted({r["entry"]["symbol"] for _, r in active} | {"SPY"}) if active else [],
            "start": str(min(ev.alerted_at_to_et_date(r["entry"]["alerted_at"])
                             for _, r in active) - timedelta(days=7)) if active else None}


def checked_calendar(sessions, cutoff):
    if not isinstance(sessions, list) or not sessions:
        raise ValueError("Explicit completed-session calendar required")
    dates = [cutoff_date(s) for s in sessions]
    if dates != sorted(set(dates)) or cutoff not in sessions:
        raise ValueError("Calendar must be unique, sorted and contain cutoff")
    return pd.DatetimeIndex([s for s in sessions if s <= cutoff])


def bundle(frame, cutoff):
    if not isinstance(frame.columns, pd.MultiIndex) or frame.columns.nlevels != 2 or not frame.columns.is_unique:
        raise ValueError("Expected unique cached provider (field,symbol) columns")
    idx = pd.DatetimeIndex(frame.index)
    if idx.tz is not None or not idx.is_unique or not idx.is_monotonic_increasing or not idx.equals(idx.normalize()):
        raise ValueError("Cached daily dates must be unique, ordered and timezone-free")
    return frame.loc[idx <= pd.Timestamp(cutoff)].copy()


def series(frame, field, symbol):
    if (field, symbol) not in frame.columns:
        return None
    s = pd.to_numeric(frame[(field, symbol)], errors="coerce")
    return s if s.notna().any() else None


def covered_actions(s, expected):
    if s is None:
        return None
    v = s.reindex(expected)
    if v.isna().any() or any(not math.isfinite(x) or x < 0 for x in v):
        return None
    return s


def csv_result(row):
    return {f: "" if row.get(f) is None else str(row[f]) for f in ev.CSV_FIELDS}


def advance(state, frame, sessions, cutoff, provenance):
    active = eligible(state, cutoff)
    calendar = checked_calendar(sessions, cutoff)
    frame = bundle(frame, cutoff)
    out = copy.deepcopy(state)
    d = cutoff_date(cutoff)
    for key, _ in active:
        rec = out["records"][key]
        e = rec["entry"]
        symbol = e["symbol"]
        alert_day = ev.alerted_at_to_et_date(e["alerted_at"])
        anchors = calendar[calendar <= pd.Timestamp(alert_day)]
        stock = series(frame, "Close", symbol)
        spy = series(frame, "Close", "SPY")
        splits = series(frame, "Stock Splits", symbol)
        lows = series(frame, "Low", symbol)
        highs = series(frame, "High", symbol)
        div = None
        spy_div = None
        block = None
        expected = pd.DatetimeIndex([])
        if anchors.empty:
            block = "calendar_anchor_unavailable"
        else:
            anchor = anchors[-1]
            expected = calendar[calendar > anchor][:20]
            basis_dates = pd.DatetimeIndex([anchor]).append(expected)
            if covered_actions(splits, basis_dates) is None:
                block = "split_session_coverage_unavailable"
            else:
                end = basis_dates[-1].date()
                block = ev.price_basis_blocks({key: e}, {symbol: splits},
                            {symbol: lows}, {symbol: highs}, sessions, end).get(symbol)
            div = covered_actions(series(frame, "Dividends", symbol), expected)
            spy_div = covered_actions(series(frame, "Dividends", "SPY"), expected)
        row = ev.evaluate_signal(e, stock, spy, div, div is not None, d,
                                 sessions=sessions, spy_dividends=spy_div,
                                 quality_block=block)
        rec["result"] = csv_result(row)
        rec["issue"] = row["notes"] or None
        targets(out, key, rec["result"], "READY")
        if not block and stock is not None and len(expected):
            values = stock.reindex(expected)
            if values.notna().all() and all(math.isfinite(x) and x > 0 for x in values):
                rec["progress"] = {"observed_session": str(expected[-1].date()),
                    "trading_days": len(expected), "latest_close": float(values.iloc[-1]),
                    "latest_return_pct": ev.pct_return(e["price"], float(values.iloc[-1])),
                    "adverse_close_pct": ev.max_drawdown_pct(values, anchors[-1].date(), e["price"])}
        if row["evaluation_status"] == "OK":
            required = ("t20_return_pct", "dividend_adjusted_t20_return_pct",
                        "spy_t20_return_pct", "spy_dividend_adjusted_t20_return_pct",
                        "excess_dividend_adjusted_t20_return_pct")
            missing = [k for k in required if row.get(k) is None]
            if missing:
                rec["issue"] = "completed_price_window_incomplete_metrics:" + ",".join(missing)
            else:
                rec["status"] = "FROZEN"
                milestone(out, key, "t20", row["t20_date"], 20, "READY")
    out["as_of"] = cutoff
    out["last_inputs"] = copy.deepcopy(provenance)
    return out


def publish(path, state):
    """Atomic no-overwrite publication; identical replay is a no-op."""
    path = Path(path)
    data = (json.dumps(state, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".p1-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() == data:
                return "UNCHANGED"
            raise
        return "CREATED"
    finally:
        Path(temp).unlink(missing_ok=True)


def verified(path, digest):
    raw = Path(path).read_bytes()
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Input checksum mismatch: " + str(path))
    return raw


def archive(raw):
    a = json.loads(raw)
    h = a["history"]
    validate_history(h)
    digest = a["source_sha256"]
    if (not re.fullmatch(r"[0-9a-f]{64}", digest)
            or digest != a["last_good_sha256"] or a["records"] != len(h)):
        raise ValueError("Archive history integrity metadata mismatch")
    return h


def summary(state):
    counts = {k: sum(r["status"] == k for r in state["records"].values())
              for k in ("FROZEN", "EXCLUDED", "ACTIVE")}
    return {"as_of": state["as_of"], "records": len(state["records"]), "counts": counts,
            "active_symbols": sorted(r["entry"]["symbol"] for r in state["records"].values()
                                     if r["status"] == "ACTIVE"),
            "ready_events": sum(e["disposition"] == "READY" for e in state["events"].values()),
            "baseline_events": sum(e["disposition"] == "BASELINE" for e in state["events"].values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("seed", "plan", "advance"):
        p = subs.add_parser(name)
        p.add_argument("--archive", required=True)
        p.add_argument("--archive-sha", required=True)
        p.add_argument("--as-of", required=True)
        if name != "seed":
            p.add_argument("--state", required=True)
        if name != "plan":
            p.add_argument("--out", required=True)
        if name == "seed":
            for k in ("old-history", "old-history-sha", "baseline", "baseline-sha"):
                p.add_argument("--" + k, required=True)
        if name == "advance":
            for k in ("bars", "bars-sha", "calendar", "calendar-sha"):
                p.add_argument("--" + k, required=True)
    a = parser.parse_args()
    if cutoff_date(a.as_of) >= datetime.now(ev.ET_ZONE).date():
        raise ValueError("Offline candidate requires a prior completed session")
    current = archive(verified(a.archive, a.archive_sha))
    if a.command != "plan":
        dest = Path(a.out).resolve()
        if not dest.is_relative_to((ROOT / ".runtime").resolve()):
            raise ValueError("Private state output must stay under ignored .runtime")
    if a.command == "seed":
        old = json.loads(verified(a.old_history, a.old_history_sha))
        rows = list(csv.DictReader(io.StringIO(verified(a.baseline, a.baseline_sha).decode())))
        state = seed_state(old, current, rows, a.as_of,
                           {"history_sha256": a.old_history_sha, "results_sha256": a.baseline_sha,
                            "archive_sha256": a.archive_sha})
    else:
        state = reconcile(json.loads(Path(a.state).read_text(encoding="utf-8")), current)
        if a.command == "plan":
            print(json.dumps(plan(state, a.as_of), sort_keys=True))
            return
        raw = verified(a.bars, a.bars_sha)
        frame = pd.read_csv(io.BytesIO(raw), header=[0, 1], index_col=0, parse_dates=True)
        sessions = json.loads(verified(a.calendar, a.calendar_sha))
        state = advance(state, frame, sessions, a.as_of,
                        {"archive_sha256": a.archive_sha, "bars_sha256": a.bars_sha,
                         "calendar_sha256": a.calendar_sha})
    print(publish(dest, state), json.dumps(summary(state), sort_keys=True))


if __name__ == "__main__":
    main()
