#!/usr/bin/env python3
"""Read-only shadow report derived from one accepted P1 state and its cache.

No provider, scheduler, Telegram transport or uploader. The existing controller
owns immutable local publication and delivery. Keep policy registrations fixed.
"""
from datetime import date
import html
import re

from tools import dqp_shadow_scoring as v1
from tools import dqp_shadow_research as research

OPPORTUNITY_REGISTERED = "2026-12-15T17:38:14Z"
RESEARCH_REGISTERED = "2026-12-15T17:49:39Z"
OPPORTUNITY_HASH = "dd0ab8bcc3a641e2971f5c0c58a0cd890c535a2f2d61f984f25df778756a1480"
RESEARCH_HASH = "f7a92675904ad1b8c068b5c703404df8bac276b807cd5e34704e305b722fb8a7"
MAX_WEEKLY_SIGNALS = 20
MAX_RECORDS = 1000


def cache_bars(frame, cutoff):
    """Reuse existing frame; never download or infer missing actions."""
    columns = list(frame.columns)
    if len(set(columns)) != len(columns):
        raise ValueError("Duplicate cache columns")
    bars = {}
    seen = set()
    for stamp, row in frame.iterrows():
        day = stamp.date().isoformat()
        if day > cutoff or day in seen:
            raise ValueError("Unexpected cache session")
        seen.add(day)
        for (field, symbol), val in zip(columns, row):
            if field in ("Close", "Stock Splits"):
                k = "close" if field == "Close" else "split"
                bars.setdefault(symbol, {}).setdefault(day, {})[k] = v1.numeric(val)
    return bars


def build_report(state, frame, sessions, result):
    if (v1.digest(v1.canonical(v1.POLICY)) != OPPORTUNITY_HASH or
            v1.digest(v1.canonical(research.POLICY)) != RESEARCH_HASH):
        raise ValueError("Unregistered scoring policy")
    cutoff = result["as_of"]
    if date.fromisoformat(cutoff).isoformat() != cutoff or state["as_of"] != cutoff:
        raise ValueError("Shadow cutoff mismatch")
    if len(state["records"]) > MAX_RECORDS:
        raise ValueError("Shadow inventory limit")
    records = {}
    for key, rec in state["records"].items():
        e = rec["entry"]
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", e["symbol"]):
            raise ValueError("Invalid shadow symbol")
        # A tracker state may reconcile alerts newer than its completed cutoff.
        if v1.timestamp(e["alerted_at"]).astimezone(research.ET).date().isoformat() <= cutoff:
            records[key] = rec
    filtered = {"as_of": cutoff, "records": records}
    opp = v1.build_report(filtered, OPPORTUNITY_REGISTERED)
    risk = research.state_risk_report(filtered, cache_bars(frame, cutoff),
                                      sessions, RESEARCH_REGISTERED)
    ablation = research.factor_ablation(filtered, RESEARCH_REGISTERED)
    # Retain exact per-factor explanations but no raw bars or arbitrary entry fields.
    signals = {x["signal_key"]: x for x in opp["signals"]}
    for key, item in signals.items():
        item["price_risk"] = risk["signals"][key]
    return {"schema_version": 1, "as_of": cutoff,
            "evaluation_status": result["status"],
            "state_sha256": result["state_sha256"], "cache_sha256": result["cache_sha256"],
            "calendar_sha256": result["provenance"]["calendar_sha256"],
            "opportunity_registered_at": OPPORTUNITY_REGISTERED,
            "research_registered_at": RESEARCH_REGISTERED,
            "opportunity_policy_sha256": OPPORTUNITY_HASH,
            "research_policy_sha256": RESEARCH_HASH,
            "excluded_future_alerts": len(state["records"]) - len(records),
            "opportunity_cohorts": opp["cohorts"],
            "risk_basis": risk["basis"], "risk_cohorts": risk["cohorts"],
            "factor_ablation": ablation, "signals": signals}


def _fmt(value):
    return "UNKNOWN" if value is None else f"{value:+.2f}"


def _score(value):
    return "UNKNOWN" if value is None else f"{value}/100"


def signal_line(item):
    return (html.escape(item["symbol"]) + ": opportunity " + _score(item["score"])
            + " (" + item["priority"] + "), price risk "
            + _score(item["price_risk"]["score"]) + " (" + item["price_risk"]["band"] + ")")


def milestone_suffix(report, key):
    item = report["signals"].get(key)
    if item is None:
        return " | shadow UNKNOWN"
    return (" | opp " + _score(item["score"]) + "; price risk "
            + _score(item["price_risk"]["score"]))


def weekly_text(report, weekly_key):
    """Bounded text; report is cumulative, individual rows cover that week."""
    p = report["opportunity_cohorts"]["PROSPECTIVE"]
    lines = ["", "SHADOW v1 | prospective only",
             "Cumulative: all / prioritized / standard / deprioritized / unknown"]
    for label, m in [("All", p["all"])] + [
            (label, p["priorities"][key]) for label, key in
            (("Prioritized","PRIORITIZE"),("Standard","STANDARD"),
             ("Deprioritized","DEPRIORITIZE"),("Unknown","UNKNOWN"))]:
        lines.append(f"{label}: {m['records']} records, {m['mature']} mature; "
                     f"median net {_fmt(m['median_net_pct_assumed_0_20'])}%")
    lines.append("Net assumes 0.20% cost; not actual fills.")
    risk = report["risk_cohorts"]["PROSPECTIVE"]
    lines.append("Price risk (retrospective prior bars, counts): " +
                 ", ".join(f"{key} {risk[key]['records']}"
                           for key in ("LOW","ELEVATED","HIGH","UNKNOWN")))
    lines.append("Factor removal: change in median net return (pp)")
    ab = report["factor_ablation"]["PROSPECTIVE"]
    for key, name in (("ex_date_timing","Timing"),("ma200_distance","MA200"),
                      ("rsi","RSI"),("yield","Yield")):
        m = ab["without"][key]
        lines.append(f"{name}: {_fmt(m['median_net_delta_pp'])}; "
                     f"mature {m['selected']['mature']}; missed positive {m['missed_positive_total']}")
    lines.append("This week's delivered prospective signals:")
    week = []
    for item in report["signals"].values():
        if item["cohort"] != "PROSPECTIVE":
            continue
        d = v1.timestamp(item["alerted_at"]).astimezone(research.ET).date()
        y, w, _ = d.isocalendar()
        if f"{y}-W{w:02d}" == weekly_key:
            week.append(item)
    week.sort(key=lambda i: (i["alerted_at"], i["signal_key"]))
    lines.extend(signal_line(item) for item in week[:MAX_WEEKLY_SIGNALS])
    if not week:
        lines.append("None")
    if len(week) > MAX_WEEKLY_SIGNALS:
        lines.append(f"{len(week)-MAX_WEEKLY_SIGNALS} additional rows in private device report.")
    lines.append("Research only. No signal suppressed. No proven edge.")
    return "\n".join(lines)
