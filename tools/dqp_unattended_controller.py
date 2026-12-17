#!/usr/bin/env python3
"""DQP P1 unattended evaluation candidate; explicit live gates, private evidence.

Uses the validated offline tracker and existing Telegram transport. No scanner,
order execution, public publication, scheduler installation or secret logging.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import io
import json
import logging
import math
import os
import re
import statistics
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import dqp_incremental_tracker as tracker
from tools import dqp_performance_evaluator as evaluator
from telegram_delivery import send_telegram

MAX_ACTIVE_RECORDS = 64
MAX_BATCH_SYMBOLS = 65
MAX_BATCH_DAYS = 60
MAX_PRIVATE_BYTES = 64 * 1024 * 1024
MAX_RUNS = 366
FIELDS = ("Close", "Low", "High", "Dividends", "Stock Splits")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def read_json(path):
    return json.loads(Path(path).read_bytes())


def immutable(path, raw):
    """Atomic no-overwrite publication by cooperating writers, without hardlinks.

    A per-target exclusive lock serializes publishers. Interrupted publication
    fails closed until an operator reconciles the lock and any temporary file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = path.with_name("." + path.name + ".publish.lock")
    try:
        lock_fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise RuntimeError("Evidence publication locked; reconcile before retry") from exc
    temp = None
    try:
        os.close(lock_fd)
        if path.exists():
            if path.read_bytes() != raw:
                raise FileExistsError("Immutable evidence conflict: " + path.name)
            return
        fd, temp = tempfile.mkstemp(prefix=".p1-", dir=path.parent)
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        # Only the holder of this lock may publish this destination.
        if path.exists():
            if path.read_bytes() != raw:
                raise FileExistsError("Immutable evidence conflict: " + path.name)
            return
        os.replace(temp, path)
        if os.name == "posix":
            fd_dir = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd_dir)
            finally:
                os.close(fd_dir)
    finally:
        if temp is not None:
            Path(temp).unlink(missing_ok=True)
        lock.unlink(missing_ok=True)


def save_json(path, value):
    immutable(path, json_bytes(value))


def verified_read(path, sha):
    raw = Path(path).read_bytes()
    if digest(raw) != sha:
        raise ValueError("Private evidence checksum mismatch: " + Path(path).name)
    return raw


@contextmanager
def cycle_lock(root):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = root / "cycle.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise RuntimeError("P1 cycle already active or interrupted; inspect lock before recovery") from exc
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(str(os.getpid()))
            handle.flush()
            os.fsync(handle.fileno())
        yield
    finally:
        lock.unlink(missing_ok=True)


def guard_capacity(root, reserve=0):
    size = 0
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ValueError("Symlink in private evidence storage")
        if p.is_file():
            size += p.stat().st_size
    if size + reserve > MAX_PRIVATE_BYTES:
        raise RuntimeError("Private evidence capacity reached; no automatic deletion")
    runs = root / "runs"
    if runs.exists() and sum(p.is_dir() for p in runs.iterdir()) > MAX_RUNS:
        raise RuntimeError("Private evidence retention limit reached; operator review required")


def frame_bytes(frame):
    return gzip.compress(frame.to_csv(lineterminator="\n").encode(), mtime=0)


def load_frame(raw):
    return pd.read_csv(io.BytesIO(gzip.decompress(raw)), header=[0, 1],
                       index_col=0, parse_dates=True, float_precision="round_trip")


def clean_frame(frame, cutoff):
    frame = tracker.bundle(frame, cutoff)
    return frame.loc[:, frame.columns.get_level_values(0).isin(FIELDS)].copy()


def cache_store(root, frame):
    raw = frame_bytes(frame)
    sha = digest(raw)
    path = root / "cache" / (sha + ".csv.gz")
    guard_capacity(root, 0 if path.exists() else len(raw))
    immutable(path, raw)
    return sha


def read_cache(root, sha):
    if not re.fullmatch(r"[a-f0-9]{64}", sha):
        raise ValueError("Invalid cache digest")
    return load_frame(verified_read(root / "cache" / (sha + ".csv.gz"), sha))


def missing_plan(state, frame, sessions, cutoff):
    """Only observations needed by active, already alerted 20-session windows."""
    active = tracker.eligible(state, cutoff)
    if len(active) > MAX_ACTIVE_RECORDS:
        raise RuntimeError("Active-record limit exceeded; bounded catch-up required")
    calendar = tracker.checked_calendar(sessions, cutoff)
    needs = {}

    def add(symbol, day, fields):
        for field in fields:
            try:
                v = float(frame.loc[day, (field, symbol)])
                valid = math.isfinite(v) and (v >= 0 if field in ("Dividends", "Stock Splits") else v > 0)
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                needs.setdefault(symbol, set()).add(day.date().isoformat())

    for _, record in active:
        entry = record["entry"]
        symbol = entry["symbol"]
        alert = evaluator.alerted_at_to_et_date(entry["alerted_at"])
        anchors = calendar[calendar <= pd.Timestamp(alert)]
        if anchors.empty:
            raise ValueError("Calendar does not cover active signal anchor")
        anchor = anchors[-1]
        following = calendar[calendar > anchor][:20]
        add(symbol, anchor, ("Close", "Low", "High", "Stock Splits"))
        add("SPY", anchor, ("Close", "Stock Splits"))
        for day in following:
            add(symbol, day, ("Close", "Dividends", "Stock Splits"))
            add("SPY", day, ("Close", "Dividends", "Stock Splits"))
        for day in pd.DatetimeIndex([anchor]).append(following):
            try:
                split = float(frame.loc[day, ("Stock Splits", "SPY")])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(split) and split != 0:
                raise ValueError("Benchmark split requires verified comparable price basis")
    return [{"symbol": symbol, "sessions": sorted(days)} for symbol, days in sorted(needs.items())]


def request_for(missing):
    if not missing:
        return None
    days = [d for item in missing for d in item["sessions"]]
    request = {"symbols": [item["symbol"] for item in missing],
               "start": min(days), "end": max(days)}
    span = (date.fromisoformat(request["end"]) - date.fromisoformat(request["start"])).days + 1
    if len(request["symbols"]) > MAX_BATCH_SYMBOLS or span > MAX_BATCH_DAYS:
        raise RuntimeError("Missing-data request exceeds bounded P1 batch")
    return request


def provider_frame(incoming, request, cutoff):
    if not isinstance(incoming, pd.DataFrame):
        raise ValueError("Invalid provider response")
    # Check the raw response before clipping; unexpected future bars are defects.
    idx = pd.DatetimeIndex(incoming.index)
    if len(idx) and (idx.min() < pd.Timestamp(request["start"])
                     or idx.max() > pd.Timestamp(request["end"])):
        raise ValueError("Unexpected provider dates")
    incoming = clean_frame(incoming, cutoff)
    if not set(incoming.columns.get_level_values(1)) <= set(request["symbols"]):
        raise ValueError("Unexpected provider symbols")
    return incoming


def merge_observations(old, incoming, request, cutoff):
    incoming = provider_frame(incoming, request, cutoff)
    overlap = old.index.intersection(incoming.index)
    for col in old.columns.intersection(incoming.columns):
        a, b = old.loc[overlap, col], incoming.loc[overlap, col]
        both = a.notna() & b.notna()
        # A changed historical basis is a data-quality incident, not an overwrite.
        if any(not math.isclose(float(x), float(y), rel_tol=1e-10, abs_tol=1e-10)
               for x, y in zip(a[both], b[both])):
            raise ValueError("Provider conflicts with accepted cached observations")
    return old.combine_first(incoming).sort_index().sort_index(axis=1)


def retrieve_once(run, root, cache, missing, cutoff, fetch):
    request = request_for(missing)
    if request is None:
        return cache, None
    intent = run / "request.json"
    receipt = run / "batch.json"
    delta = run / "delta.csv.gz"
    if intent.exists():
        if read_json(intent) != request:
            raise RuntimeError("Existing batch intent differs; operator reconciliation required")
        if not receipt.exists():
            raise RuntimeError("Previous batch outcome unknown; no same-cutoff retry")
        saved = read_json(receipt)
        if saved["request"] != request:
            raise ValueError("Batch receipt request mismatch")
        incoming = load_frame(verified_read(delta, saved["delta_sha256"]))
    else:
        if fetch is None:
            raise RuntimeError("Missing completed-session data; network gate is disabled")
        # Reserve storage before any network call. No automatic cleanup or retries.
        guard_capacity(root, 2 * len(frame_bytes(cache)) + 2 * 1024 * 1024)
        save_json(intent, request)
        try:
            incoming = fetch(request["symbols"], request["start"], request["end"])
        except Exception as exc:
            save_json(run / "batch_failure.json", {"outcome": "provider_unconfirmed",
                                                   "type": type(exc).__name__})
            raise RuntimeError("Bounded provider batch failed; no same-cutoff retry") from None
        incoming = provider_frame(incoming, request, cutoff)
        raw = frame_bytes(incoming)
        guard_capacity(root, len(raw))
        immutable(delta, raw)
        save_json(receipt, {"request": request, "delta_sha256": digest(raw)})
    return merge_observations(cache, incoming, request, cutoff), request


def score(state):
    rows = [r["result"] for r in state["records"].values() if r["status"] == "FROZEN"]

    def values(field):
        return [float(r[field]) for r in rows if r.get(field) not in ("", None)]

    total = values("dividend_adjusted_t20_return_pct")
    excess = values("excess_dividend_adjusted_t20_return_pct")
    price = values("t20_return_pct")
    wins = sum(v > 0 for v in total)
    return {"mature": len(rows), "total_return_coverage": len(total),
            "positive_total": wins,
            "win_rate_pct": round(100 * wins / len(total), 4) if total else None,
            "median_total_return_pct": statistics.median(total) if total else None,
            "median_price_return_pct": statistics.median(price) if price else None,
            "benchmark_coverage": len(excess), "beat_spy_total": sum(v > 0 for v in excess),
            "median_total_excess_pp": statistics.median(excess) if excess else None,
            "plus_3_hits": sum(r.get("plus_3_status") == "OK" for r in rows),
            "plus_5_hits": sum(r.get("plus_5_status") == "OK" for r in rows)}


def previous_evaluation(root, cutoff):
    runs = root / "runs"
    for batch in runs.glob("*/batch.json"):
        if batch.parent.name < cutoff and not (batch.parent / "evaluation.json").exists():
            raise RuntimeError("Resume or reconcile saved prior batch before requesting later data")
    found = sorted(p for p in runs.glob("*/evaluation.json") if p.parent.name <= cutoff)
    if any(p.parent.name > cutoff for p in runs.glob("*/evaluation.json")):
        raise ValueError("Evaluation cutoff would regress")
    return found[-1] if found else None


def load_evaluation(root, path):
    result = read_json(path)
    if result["as_of"] != path.parent.name:
        raise ValueError("Evidence cutoff mismatch")
    state = json.loads(verified_read(path.parent / "state.json", result["state_sha256"]))
    frame = read_cache(root, result["cache_sha256"])
    return result, state, frame


def delivery_inventory(root):
    journal = root / "notifications"
    seen = set()
    outcomes = []
    for path in sorted(journal.glob("*.intent.json")):
        intent = read_json(path)
        keys = intent["keys"]
        if seen.intersection(keys) or len(keys) != len(set(keys)):
            raise ValueError("Duplicate notification journal keys")
        seen.update(keys)
        result_path = journal / (path.name.removesuffix(".intent.json") + ".result.json")
        if not result_path.exists():
            outcomes.append("UNCONFIRMED")
            continue
        result = read_json(result_path)
        if result["intent_sha256"] != digest(path.read_bytes()):
            raise ValueError("Notification receipt checksum mismatch")
        outcomes.append("DELIVERED" if result["delivered"] else "UNCONFIRMED")
    return seen, outcomes


def attempt_notification(root, keys, kind, cutoff, message, send):
    journal = root / "notifications"
    message_id = digest(json_bytes(keys))
    path = journal / (message_id + ".intent.json")
    save_json(path, {"keys": keys, "kind": kind, "as_of": cutoff,
                     "message_sha256": digest(message.encode())})
    try:
        outcome = send(kind, message_id[:16], message)
        delivered = (outcome.attempted is True and outcome.delivered is True
                     and outcome.outcome == "delivered" and outcome.status_code == 200)
        code = outcome.status_code if isinstance(outcome.status_code, int) else None
        label = "delivered" if delivered else "unconfirmed"
    except Exception:
        delivered, code, label = False, None, "transport_unknown"
    save_json(journal / (message_id + ".result.json"),
              {"intent_sha256": digest(path.read_bytes()), "delivered": delivered,
               "status_code": code, "outcome": label})


def notify(root, state, seed_state, cutoff, weekly_key, send, evaluation_status,
           shadow=None, shadow_unavailable=False):
    seen, outcomes = delivery_inventory(root)
    if send is None:
        return "UNCONFIRMED" if "UNCONFIRMED" in outcomes else "DISABLED"
    pending = []
    for key, event in sorted(state["events"].items()):
        event_key = "event:" + key
        if event["disposition"] != "READY" or key in seed_state["events"] or event_key in seen:
            continue
        rec = state["records"][event["signal_key"]]
        symbol = html.escape(rec["entry"]["symbol"])
        kind = {"plus_3": "+3% close target", "plus_5": "+5% close target", "t20": "T+20"}[event["kind"]]
        suffix = ""
        if event["kind"] == "t20":
            suffix = " total " + html.escape(rec["result"]["dividend_adjusted_t20_return_pct"]) + "%"
        if shadow is not None:
            from tools.dqp_shadow_reporting import milestone_suffix
            shadow_suffix = milestone_suffix(shadow, event["signal_key"])
        else:
            shadow_suffix = " | shadow unavailable" if shadow_unavailable else ""
        pending.append((event_key, f"{symbol}: {kind}{suffix} ({event['session']}, day {event['trading_days']})" + shadow_suffix))
    # Bounded batches; intent keys survive restarts, including ambiguous delivery.
    for i in range(0, len(pending), 25):
        batch = pending[i:i + 25]
        message = "DQP PERFORMANCE MILESTONES\n" + cutoff + "\n" + "\n".join(x[1] for x in batch)
        message += "\nSimulated historical evaluation, not actual fills."
        if len(message) > 3900:
            raise ValueError("Performance notification exceeds safe message length")
        attempt_notification(root, [x[0] for x in batch], "performance_milestones",
                             cutoff, message, send)
    if weekly_key is not None:
        if not re.fullmatch(r"\d{4}-W\d{2}", weekly_key):
            raise ValueError("Invalid weekly notification key")
        key = "weekly:" + weekly_key
        if key not in seen:
            summary = tracker.summary(state)
            metrics = score(state)
            counts = summary["counts"]
            def fmt(v):
                return "UNKNOWN" if v is None else f"{v:+.2f}"
            message = (f"DQP WEEKLY PERFORMANCE ? {weekly_key}\nAs of {cutoff}\n"
                       f"Evaluation status: {evaluation_status}\n"
                       f"Records {summary['records']} | completed {counts['FROZEN']} | "
                       f"pending {counts['ACTIVE']} | excluded {counts['EXCLUDED']}\n"
                       f"Positive total return: {metrics['positive_total']}/{metrics['total_return_coverage']}\n"
                       f"Median total return: {fmt(metrics['median_total_return_pct'])}%\n"
                       f"Median excess vs SPY: {fmt(metrics['median_total_excess_pp'])} pp\n"
                       "Hypothetical signal returns; strategy HOLD; no actual trades.")
            if shadow is not None:
                from tools.dqp_shadow_reporting import weekly_text
                extension = weekly_text(shadow, weekly_key)
                if len(message) + len(extension) <= 3900:
                    message += extension
                else:
                    message += "\nShadow report available privately on device; detail exceeds message limit."
            elif shadow_unavailable:
                message += "\nShadow report unavailable; core evaluation preserved."
            attempt_notification(root, [key], "performance_weekly", cutoff, message, send)
    _, outcomes = delivery_inventory(root)
    return "UNCONFIRMED" if "UNCONFIRMED" in outcomes else ("DELIVERED" if outcomes else "NO_NEW_EVENTS")


def export_ready(root, result, state, delivery_status):
    """Prepare an allowlisted, immutable private-export bundle; never push Git."""
    cutoff = result["as_of"]
    base = root / "export-ready"
    state_view = {"schema_version": 1, "as_of": cutoff,
                  "local_state_sha256": result["state_sha256"], "records": {},
                  "events": state["events"]}
    entry_fields = ("symbol", "alerted_at", "ex_date", "price", "dividend_yield_pct",
                    "ma", "rsi", "days_away")
    progress_fields = ("observed_session", "trading_days", "latest_close",
                       "latest_return_pct", "adverse_close_pct")
    for key, record in state["records"].items():
        row, progress = record["result"], record["progress"]
        state_view["records"][key] = {
            "entry": {k: record["entry"][k] for k in entry_fields if k in record["entry"]},
            "status": record["status"], "issue": record["issue"],
            "result": None if row is None else {k: row[k] for k in evaluator.CSV_FIELDS if k in row},
            "progress": None if progress is None else {k: progress[k] for k in progress_fields if k in progress}}
    attempts = []
    _, outcomes = delivery_inventory(root)
    journal = root / "notifications"
    for path in sorted(journal.glob("*.intent.json")):
        intent = read_json(path)
        if intent["as_of"] != cutoff:
            continue
        receipt_path = journal / (path.name.removesuffix(".intent.json") + ".result.json")
        receipt = read_json(receipt_path) if receipt_path.exists() else None
        attempts.append({"keys": intent["keys"], "kind": intent["kind"],
                         "intent_sha256": digest(path.read_bytes()),
                         "message_sha256": intent["message_sha256"],
                         "delivered": bool(receipt and receipt["delivered"]),
                         "status_code": receipt["status_code"] if receipt else None,
                         "outcome": receipt["outcome"] if receipt else "unconfirmed"})
    delivery = {"as_of": cutoff, "status": delivery_status, "attempts": attempts,
                "unconfirmed_journal_count": outcomes.count("UNCONFIRMED")}
    artifacts = {"evaluation.json": json_bytes(result), "state.json": json_bytes(state_view),
                 "delivery.json": json_bytes(delivery)}
    manifest = {"schema_version": 1, "as_of": cutoff, "evaluation_status": result["status"],
                "delivery_status": delivery_status, "artifacts": {}}
    pending = []
    for name, raw in artifacts.items():
        sha = digest(raw)
        rel = "artifacts/" + sha + "/" + name
        manifest["artifacts"][name] = {"path": rel, "sha256": sha}
        pending.append((base / rel, raw))
    raw = json_bytes(manifest)
    rel = "performance/" + cutoff + "/" + digest(raw) + ".json"
    pending.append((base / rel, raw))
    guard_capacity(root, sum(len(b) for path,b in pending if not path.exists()))
    for path, data in pending:
        immutable(path, data)
    return rel


def finish_cycle(root, result, state, seed_state, cutoff, weekly_key, send,
                 shadow_reporting=False, cache=None, sessions=None):
    # Keep the existing evaluation/delivery/export schema and journal intact.
    reserve = 2 * len(json_bytes(state)) + 128 * 1024
    guard_capacity(root, reserve)
    shadow = None
    extra = {}
    if shadow_reporting:
        try:
            from tools.dqp_shadow_reporting import build_report
            shadow = build_report(state, cache, sessions, result)
            raw = gzip.compress(json_bytes(shadow), mtime=0)
            if len(raw) > 512 * 1024:
                raise ValueError("Shadow report size limit")
            rel = "shadow-reports/" + cutoff + "/" + digest(raw) + ".json.gz"
            path = root / rel
            # Reserve core P1 capacity; shadow reports have their own bounded budget.
            size = sum(p.stat().st_size for p in (root / "shadow-reports").rglob("*")
                       if p.is_file())
            added = 0 if path.exists() else len(raw)
            if size + added > 8 * 1024 * 1024:
                raise RuntimeError("Shadow storage limit")
            guard_capacity(root, reserve + added)
            immutable(path, raw)
            extra = {"shadow_status": "COMPLETE", "shadow_report": rel}
        except Exception as exc:
            # Optional research must never suppress core evaluation or Telegram.
            # Do not log exception details (private input/transport data).
            shadow = None
            extra = {"shadow_status": "UNAVAILABLE", "shadow_error": type(exc).__name__}
    status = notify(root, state, seed_state, cutoff, weekly_key, send, result["status"],
                    shadow=shadow, shadow_unavailable=shadow_reporting and shadow is None)
    manifest = export_ready(root, result, state, status)
    return dict(result, delivery_status=status, export_manifest=manifest, **extra)


def run_cycle(*, root, history, seed_state, seed_bars, sessions, cutoff, fetch, send=None, weekly_key=None,
              shadow_reporting=False):
    """One deterministic completed-session cycle; injected boundaries for offline fixtures."""
    root = Path(root)
    tracker.cutoff_date(cutoff)
    tracker.checked_calendar(sessions, cutoff)
    with cycle_lock(root):
        guard_capacity(root)
        seed_identity = {"state_sha256": digest(json_bytes(seed_state)),
                         "cache_sha256": digest(frame_bytes(seed_bars))}
        save_json(root / "seed.json", seed_identity)
        prior = previous_evaluation(root, cutoff)
        if prior is not None:
            result, state, cache = load_evaluation(root, prior)
            # Verify earlier entries even on a replay; later alerts wait for next cutoff.
            tracker.reconcile(state, history)
            if result["as_of"] == cutoff:
                return finish_cycle(root, result, state, seed_state, cutoff, weekly_key, send,
                                    shadow_reporting, cache, sessions)
        else:
            state, cache = seed_state, seed_bars
        state = tracker.reconcile(state, history)
        cache = clean_frame(cache, cutoff)
        missing = missing_plan(state, cache, sessions, cutoff)
        run = root / "runs" / cutoff
        guard_capacity(root, 512 * 1024)
        # Bind a resumed request to its inputs; accepted earlier results never mutate.
        save_json(run / "inputs.json", {"history_sha256": digest(json_bytes(history)),
                                        "calendar_sha256": digest(json_bytes(sessions)),
                                        "prior_state_sha256": digest(json_bytes(state)),
                                        "prior_cache_sha256": digest(frame_bytes(cache)),
                                        "missing_before": missing})
        cache, request = retrieve_once(run, root, cache, missing, cutoff, fetch)
        after = missing_plan(state, cache, sessions, cutoff)
        sha = cache_store(root, cache)
        provenance = {"history_sha256": digest(json_bytes(history)),
                      "calendar_sha256": digest(json_bytes(sessions)),
                      "bars_sha256": sha,
                      "request": request}
        new = tracker.advance(state, cache, sessions, cutoff, provenance)
        for key, rec in state["records"].items():
            if rec["status"] in ("FROZEN", "EXCLUDED") and new["records"][key] != rec:
                raise ValueError("Accepted record changed")
        raw = json_bytes(new)
        guard_capacity(root, len(raw) + 128 * 1024)
        immutable(run / "state.json", raw)
        issues = [{"symbol": rec["entry"]["symbol"], "issue": rec["issue"]}
                  for _, rec in tracker.eligible(new, cutoff) if rec["issue"]]
        result = {"schema_version": 1, "as_of": cutoff,
                  "status": "DEGRADED" if after or issues else "COMPLETE",
                  "summary": tracker.summary(new), "performance": score(new),
                  "missing_before": missing, "missing_after": after, "issues": issues,
                  "state_sha256": digest(raw), "cache_sha256": sha,
                  "provenance": provenance}
        save_json(run / "evaluation.json", result)
        return finish_cycle(root, result, new, seed_state, cutoff, weekly_key, send,
                            shadow_reporting, cache, sessions)


def stable_history(path):
    path = Path(path)
    backup = path.with_name(path.name + ".last-good")
    marker = path.with_name(path.name + ".recovery-required")
    if marker.exists():
        raise ValueError("History recovery is required")
    raw = path.read_bytes()
    if raw != backup.read_bytes() or raw != path.read_bytes() or raw != backup.read_bytes() or marker.exists():
        raise ValueError("History primary and last-good are not a stable identical snapshot")
    history = json.loads(raw)
    tracker.validate_history(history)
    return history


def completed_session(calendar, today, requested=None):
    sessions = calendar["sessions"]
    valid = tracker.cutoff_date(calendar["valid_through"])
    if not isinstance(calendar.get("source"), str) or not calendar["source"].strip():
        raise ValueError("Verified exchange calendar source is required")
    if valid < today or not sessions or tracker.cutoff_date(sessions[-1]) > valid:
        raise ValueError("Exchange calendar is stale or invalid")
    eligible = [s for s in sessions if tracker.cutoff_date(s) < today]
    cutoff = requested or (eligible[-1] if eligible else None)
    if cutoff not in eligible:
        raise ValueError("Cutoff must be a prior completed exchange session")
    tracker.checked_calendar(sessions, cutoff)
    end = tracker.cutoff_date(cutoff)
    sunday = end + timedelta(days=6 - end.weekday())
    weekly = None
    if valid >= sunday and not any(end < tracker.cutoff_date(s) <= sunday for s in sessions):
        year, week, _ = end.isocalendar()
        weekly = f"{year}-W{week:02d}"
    return cutoff, weekly


def provider_fetch(symbols, start, end):
    """One bounded free batch. No explicit retry or per-symbol fallback."""
    return evaluator.yf.download(symbols, start=start,
                                 end=str(date.fromisoformat(end) + timedelta(days=1)),
                                 auto_adjust=False, actions=True, progress=False,
                                 threads=4, timeout=15, group_by="column")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", required=True, type=Path)
    parser.add_argument("--history", type=Path, default=ROOT / "history.json")
    for arg in ("seed-state", "seed-state-sha256", "seed-bars", "seed-bars-sha256",
                "calendar", "calendar-sha256"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--as-of")
    parser.add_argument("--enable-network", action="store_true")
    parser.add_argument("--enable-telegram", action="store_true")
    parser.add_argument("--enable-shadow-reporting", action="store_true")
    args = parser.parse_args()
    root = args.private_root.resolve()
    if not root.is_relative_to((ROOT / ".runtime").resolve()) or root == (ROOT / ".runtime").resolve():
        raise ValueError("Private controller output must be a dedicated ignored .runtime directory")
    state = json.loads(tracker.verified(args.seed_state, args.seed_state_sha256))
    raw = tracker.verified(args.seed_bars, args.seed_bars_sha256)
    frame = pd.read_csv(io.BytesIO(raw), header=[0, 1], index_col=0, parse_dates=True,
                        float_precision="round_trip")
    calendar = json.loads(tracker.verified(args.calendar, args.calendar_sha256))
    cutoff, weekly = completed_session(calendar, datetime.now(evaluator.ET_ZONE).date(), args.as_of)
    send = None
    if args.enable_telegram:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=False)
        token = os.getenv("TELEGRAM_TOKEN", "")
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
        if not token or not chat_id:
            raise ValueError("Telegram credentials unavailable; no send attempted")
        logger = logging.getLogger("dqp.performance")
        def send(kind, subject, message):
            return send_telegram(token, chat_id, message, logger, kind=kind, subject=subject, required=True)
    result = run_cycle(root=root, history=stable_history(args.history), seed_state=state,
                       seed_bars=frame, sessions=calendar["sessions"], cutoff=cutoff,
                       fetch=provider_fetch if args.enable_network else None, send=send,
                       weekly_key=weekly, shadow_reporting=args.enable_shadow_reporting)
    print(json.dumps({"as_of": cutoff, "status": result["status"],
                      "delivery_status": result["delivery_status"], "summary": result["summary"],
                      "export_manifest": result["export_manifest"],
                      **{k: result[k] for k in ("shadow_status", "shadow_report", "shadow_error")
                         if k in result}}, sort_keys=True))
    return 0 if result["status"] == "COMPLETE" and result["delivery_status"] != "UNCONFIRMED" else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError) as exc:
        # Never echo provider exceptions, credentials or private input contents.
        print("P1 STOP: " + type(exc).__name__, file=sys.stderr)
        sys.exit(2)
