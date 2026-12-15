#!/usr/bin/env python3
"""Read-only, explainable shadow score for delivered DQP signals.
No provider, Telegram, trading, scheduling or production scanner dependency.
Scores use only frozen alert inputs; outcomes are used only for comparison.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from datetime import date, datetime, timezone
from pathlib import Path

POLICY = {
    "id": "dqp-dividend-shadow-v1",
    "weights": {"ex_date_timing":40,"ma200_distance":30,"rsi":20,"yield":10},
    "rules": {
        "ex_date_timing": "7-14 inclusive:40; other nonnegative whole days:0",
        "ma200_distance": ">=5%:30; >0 and <5%:15; <=0%:0",
        "rsi": "35<=RSI<40:20; 0<=RSI<35:10; 40<=RSI<=100:0",
        "yield": ">=3%:10; 2<=yield<3%:5; 0<=yield<2%:0; >15% invalid",
    },
    "priority": {"PRIORITIZE":70,"STANDARD":50,"DEPRIORITIZE":0},
    "assumed_round_trip_cost_pct":0.20,
}
PRIORITIES = ("PRIORITIZE","STANDARD","DEPRIORITIZE","UNKNOWN")
STATUSES = ("FROZEN","ACTIVE","EXCLUDED")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def numeric(value):
    if isinstance(value,bool) or not isinstance(value,(int,float,str)):
        return None
    try:
        n=float(value)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError,OverflowError):
        return None


def timestamp(value):
    try:
        t=datetime.fromisoformat(value.replace("Z","+00:00"))
        if t.utcoffset() is None:
            raise ValueError("Timezone required")
        return t.astimezone(timezone.utc)
    except (TypeError,AttributeError,ValueError) as exc:
        raise ValueError("Invalid timezone-aware timestamp") from exc


def score_entry(entry):
    """Fixed, heuristic priority score, not a probability or trade instruction."""
    days=numeric(entry.get("days_away"))
    if days is not None and (days<0 or not days.is_integer()):
        days=None
    price,ma=numeric(entry.get("price")),numeric(entry.get("ma"))
    distance=None
    if price is not None and ma is not None and price>0 and ma>0:
        distance=(price-ma)/ma*100
        if not math.isfinite(distance): distance=None
    rsi=numeric(entry.get("rsi"))
    if rsi is not None and not 0<=rsi<=100: rsi=None
    y=numeric(entry.get("dividend_yield_pct"))
    if y is not None and not 0<=y<=15: y=None
    values={
        "ex_date_timing":(days,None if days is None else 40 if 7<=days<=14 else 0),
        "ma200_distance":(distance,None if distance is None else 30 if distance>=5 else 15 if distance>0 else 0),
        "rsi":(rsi,None if rsi is None else 20 if 35<=rsi<40 else 10 if rsi<35 else 0),
        "yield":(y,None if y is None else 10 if y>=3 else 5 if y>=2 else 0),
    }
    factors={k:{"value":round(v,6) if v is not None else None,"points":p,
                "max_points":POLICY["weights"][k],"rule":POLICY["rules"][k]}
             for k,(v,p) in values.items()}
    missing=[k for k,v in factors.items() if v["points"] is None]
    score=None if missing else sum(v["points"] for v in factors.values())
    priority=("UNKNOWN" if score is None else "PRIORITIZE" if score>=70 else
              "STANDARD" if score>=50 else "DEPRIORITIZE")
    return {"score":score,"priority":priority,"factors":factors,"missing":missing}


def median(xs):
    return round(statistics.median(xs),4) if xs else None


def metrics(rows):
    frozen=[r for r in rows if r["status"]=="FROZEN"]
    def collect(key):
        return [v for r in frozen if (v:=numeric(r["result"].get(key))) is not None]
    total=collect("dividend_adjusted_t20_return_pct")
    excess=collect("excess_dividend_adjusted_t20_return_pct")
    draw=collect("max_drawdown_pct_t20")
    cost=POLICY["assumed_round_trip_cost_pct"]
    return {"records":len(rows),"mature":len(frozen),
            "active":sum(r["status"]=="ACTIVE" for r in rows),
            "excluded":sum(r["status"]=="EXCLUDED" for r in rows),
            "total_return_coverage":len(total),"positive_total":sum(v>0 for v in total),
            "positive_net_assumed_0_20":sum(v>cost for v in total),
            "median_total_pct":median(total),"median_net_pct_assumed_0_20":median([v-cost for v in total]),
            "benchmark_coverage":len(excess),"beat_spy":sum(v>0 for v in excess),
            "median_excess_pp":median(excess),"drawdown_coverage":len(draw),
            "median_drawdown_pct":median(draw),"worst_drawdown_pct":min(draw) if draw else None,
            "plus_3_hits":sum(r["result"].get("plus_3_status")=="OK" for r in frozen),
            "plus_5_hits":sum(r["result"].get("plus_5_status")=="OK" for r in frozen)}


def build_report(state,registered_at):
    """Separate retrospective calibration from alerts after actual registration.
    The supplied timestamp must be the genuine release registration time.
    No backdating is permitted by the deployment contract.
    """
    registered=timestamp(registered_at)
    cutoff=date.fromisoformat(state["as_of"]).isoformat()
    rows=[]
    for key,record in sorted(state["records"].items()):
        entry=record["entry"]
        symbol=entry["symbol"]
        ex=date.fromisoformat(entry["ex_date"]).isoformat()
        if key!=hashlib.sha1(f"{symbol}:{ex}".encode()).hexdigest()[:12]:
            raise ValueError("Signal identity mismatch")
        if record["status"] not in STATUSES:
            raise ValueError("Unknown evaluation status")
        if record["status"]=="FROZEN" and not isinstance(record.get("result"),dict):
            raise ValueError("Frozen result missing")
        scored=score_entry(entry)
        alert=timestamp(entry["alerted_at"])
        rows.append({"signal_key":key,"symbol":symbol,"alerted_at":entry["alerted_at"],
                     "ex_date":ex,"cohort":"PROSPECTIVE" if alert>=registered else "HISTORICAL",
                     "status":record["status"],"result":record.get("result") or {},
                     **scored})
    cohorts={}
    for cohort in ("HISTORICAL","PROSPECTIVE"):
        selected=[r for r in rows if r["cohort"]==cohort]
        factors={}
        for name,max_points in POLICY["weights"].items():
            options=sorted({r["factors"][name]["points"] for r in selected
                            if r["factors"][name]["points"] is not None})
            groups={str(p):metrics([r for r in selected if r["factors"][name]["points"]==p])
                    for p in options}
            groups["UNKNOWN"]=metrics([r for r in selected if r["factors"][name]["points"] is None])
            factors[name]={"max_points":max_points,"groups":groups}
        cohorts[cohort]={"all":metrics(selected),
                         "priorities":{p:metrics([r for r in selected if r["priority"]==p]) for p in PRIORITIES},
                         "factors":factors}
    # Output scores, not duplicate raw results; aggregate outcomes remain inspectable.
    for r in rows: r.pop("result")
    return {"schema_version":1,"policy":POLICY,"policy_sha256":digest(canonical(POLICY)),
            "registered_at":registered.isoformat(),"as_of":cutoff,"cohorts":cohorts,"signals":rows}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state",required=True,type=Path)
    parser.add_argument("--state-sha256",required=True)
    parser.add_argument("--registered-at",required=True,help="Actual frozen policy registration timestamp, never backdated")
    args=parser.parse_args()
    raw=args.state.read_bytes()
    if digest(raw)!=args.state_sha256:
        raise ValueError("Input checksum mismatch")
    report=build_report(json.loads(raw),args.registered_at)
    report["input_sha256"]=digest(raw)
    print(json.dumps(report,indent=2,sort_keys=True,allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
