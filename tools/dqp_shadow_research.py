#!/usr/bin/env python3
"""DQP offline shadow research: freshness, coverage, price risk, factor ablation,
and separate exceptional non-dividend screening. No network, orders or writes.
Verified evidence is an input contract: this module does not authenticate issuers
or validate external claims merely because a URL was supplied.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from tools import dqp_shadow_scoring as v1

ET=ZoneInfo("America/New_York")
POLICY={
    "id":"dqp-shadow-research-v1",
    "opportunity_policy":v1.POLICY["id"],
    "price_basis":"prior completed NYSE session; observed after 16:00 ET and before snapshot",
    "reference_rsi":38,"reference_dividend_window_days":21,
    "cache_fill_max_symbols":25,
    "scan_cache_provenance":"symbol, cache SHA-256, source, prior session and pre-snapshot observation time required",
    "state_risk_basis":"retrospective pre-alert bars, not proof of contemporaneous availability",
    "risk":{"sessions":21,"volatility_annual_pct_bins":[20,35],"volatility_points":[0,30,60],
            "drawdown_pct_bins":[5,10],"drawdown_points":[0,20,40]},
    "nondividend":{"strategy_id":"dqp-exceptional-nondividend-v1","min_ma_distance_pct":5,
                   "rsi_min":35,"rsi_max_exclusive":38,"max_risk_score":40,
                   "min_avg_dollar_volume_20d":20000000,"min_days_to_earnings":8,
                   "financial_period_max_age_days":150,"fundamentals_verification_max_age_days":30,
                   "other_evidence_max_age_days":7},
    "ablation":{"selection_threshold":70,"normalize_remaining_weights":True,
                "common_complete_score_cohort":True},
}
DIVIDEND_GATES={"no_ex_date_available","stale_or_past_ex_date","ex_date_outside_window"}
SYMBOL=re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,11}\Z")
MAX_INPUT=8*1024*1024


def day(value):
    if not isinstance(value,str):
        raise ValueError("Invalid date")
    d=date.fromisoformat(value)
    if d.isoformat()!=value:
        raise ValueError("Noncanonical date")
    return d


def optional_day(value):
    try:return day(value)
    except (ValueError,TypeError):return None


def session_window(sessions,as_of,n):
    if not isinstance(sessions,list) or not sessions:
        return None
    d=day(as_of)
    ds=[day(s) for s in sessions]
    if ds!=sorted(set(ds)):
        raise ValueError("Exchange sessions must be sorted and unique")
    if d>ds[-1]:
        return None
    prior=[s for s in sessions if day(s)<d]
    return prior[-n:] if len(prior)>=n else None


def source_ref(value):
    if not isinstance(value,str) or len(value)>2048:
        return False
    try:
        p=urlparse(value)
        return p.scheme=="https" and bool(p.hostname) and p.username is None and p.password is None
    except ValueError:return False


def evidence_current(doc,snapshot,max_age=7):
    if not isinstance(doc,dict) or not source_ref(doc.get("source")):
        return False
    try:
        delta=snapshot-v1.timestamp(doc.get("verified_at"))
        return timedelta(0)<=delta<=timedelta(days=max_age)
    except ValueError:return False


def tech_values(row):
    p,m,r=(v1.numeric(row.get(k)) for k in ("price","ma200","rsi14"))
    return (p,m,r) if p is not None and m is not None and r is not None and p>0 and m>0 and 0<=r<=100 else None


def price_quality(row,evidence,snapshot_time,sessions):
    stamp=v1.timestamp(snapshot_time)
    today=stamp.astimezone(ET).date().isoformat()
    prior=session_window(sessions,today,1)
    result={"status":"UNKNOWN","expected_session":prior[-1] if prior else None,
            "observed_session":None,"matches_report":None}
    if not prior or not evidence or not evidence.get("price_session"):
        return result
    observed=optional_day(evidence.get("price_session"))
    result["observed_session"]=observed.isoformat() if observed else None
    if evidence.get("symbol")!=row.get("symbol") or not observed or not source_ref(evidence.get("price_source")):
        return dict(result,status="INVALID")
    try:
        observed_at=v1.timestamp(evidence.get("observed_at"))
    except ValueError:
        return dict(result,status="INVALID")
    close_time=datetime.combine(observed,time(16),ET)
    if observed_at<close_time or observed_at>stamp or observed.isoformat() not in sessions or observed>=day(today):
        return dict(result,status="INVALID")
    if tech_values(evidence) is None:
        return dict(result,status="INVALID")
    if tech_values(row) is not None:
        result["matches_report"]=tech_values(row)==tech_values(evidence)
    return dict(result,status="FRESH" if observed.isoformat()==prior[-1] else "STALE")


def dividend_quality(row,evidence,snapshot_time,window):
    stamp=v1.timestamp(snapshot_time)
    today=stamp.astimezone(ET).date()
    raw=row.get("ex_date") or row.get("chosen_ex_date")
    reported=optional_day(raw)
    if raw and not reported:
        return {"status":"INVALID","reported_date":None,"issuer_date":None}
    result={"reported_date":reported.isoformat() if reported else None,"issuer_date":None}
    d=evidence.get("dividend",{}) if evidence.get("symbol")==row.get("symbol") else {}
    if evidence_current(d,stamp):
        if d.get("status")=="NONPAYER":
            return dict(result,status="MISMATCH" if reported and reported>=today else "CONFIRMED_NONPAYER")
        if d.get("status")=="DECLARED":
            ex=optional_day(d.get("ex_date"))
            if not ex:return dict(result,status="INVALID")
            result["issuer_date"]=ex.isoformat()
            if reported and reported!=ex:return dict(result,status="MISMATCH")
            if not reported:return dict(result,status="MISSING_IN_REPORT")
            days=(ex-today).days
            return dict(result,status="VERIFIED_PAST" if days<0 else
                        "VERIFIED_FORWARD_IN_WINDOW" if days<=window else "VERIFIED_FORWARD_OUTSIDE_WINDOW")
    if not reported:return dict(result,status="UNKNOWN")
    days=(reported-today).days
    return dict(result,status="PAST_UNVERIFIED" if days<0 else
                "FORWARD_UNVERIFIED_IN_WINDOW" if days<=window else "FORWARD_UNVERIFIED_OUTSIDE_WINDOW")


def coverage(rows,evidence,snapshot_time,sessions,rsi_threshold=38,window=21,batch_limit=25,cursor=""):
    stamp=v1.timestamp(snapshot_time)
    scan_day=stamp.astimezone(ET).date().isoformat()
    if type(batch_limit) is not int or not 1<=batch_limit<=25:
        raise ValueError("Cache-fill plan cap is 1-25 symbols")
    if not 0<rsi_threshold<=100 or type(window) is not int or not 1<=window<=365:
        raise ValueError("Invalid reference thresholds")
    if not 1<=len(rows)<=1000:
        raise ValueError("Invalid universe size")
    symbols=[r.get("symbol") for r in rows]
    if any(not isinstance(s,str) or not SYMBOL.fullmatch(s) for s in symbols) or len(set(symbols))!=len(symbols):
        raise ValueError("Missing or duplicate universe symbol")
    if any(r.get("scan_date")!=scan_day for r in rows):
        raise ValueError("Mixed or incorrect scan dates")
    if set(evidence)-set(symbols):
        raise ValueError("Evidence outside observed universe")
    price_counts=Counter();div_counts=Counter();reasons=Counter()
    observed=observed_pass=fresh=verified_pass=suppressed=0
    missing=[];details=[]
    for row in sorted(rows,key=lambda x:x["symbol"]):
        symbol=row["symbol"];e=evidence.get(symbol,{})
        p=price_quality(row,e,snapshot_time,sessions)
        d=dividend_quality(row,e,snapshot_time,window)
        price_counts[p["status"]]+=1;div_counts[d["status"]]+=1
        reason=row.get("reason_category") or "unknown"
        reasons[reason]+=1
        tech=tech_values(row)
        observed+=tech is not None
        observed_pass+=bool(tech and tech[0]>tech[1] and tech[2]<rsi_threshold)
        is_fresh=p["status"]=="FRESH"
        fresh+=is_fresh
        passes=None
        if is_fresh:
            t=tech_values(e)
            passes=t[0]>t[1] and t[2]<rsi_threshold
            verified_pass+=passes
            suppressed+=bool(passes and reason in DIVIDEND_GATES)
        else:
            missing.append(symbol)
        details.append({"symbol":symbol,"original_reason":reason,"observed_technical":tech is not None,
                        "price_quality":p,"dividend_quality":d,"verified_reference_technical_pass":passes})
    plan=([s for s in missing if s>cursor]+[s for s in missing if s<=cursor])[:batch_limit]
    return {"universe":len(rows),"observed_technical":observed,"observed_reference_technical_pass":observed_pass,
            "verified_fresh_technical":fresh,"verified_technical_pass":verified_pass,
            "missing_or_unverified_technical":len(missing),"verified_technical_pass_skipped_at_dividend_gate":suppressed,
            "price_status":dict(price_counts),"dividend_status":dict(div_counts),"original_reasons":dict(reasons),
            "technical_cache_fill_plan":plan,"next_cursor":plan[-1] if plan else cursor,
            "reference_rsi":rsi_threshold,"reference_window_days":window,"details":details}


def complete_closes(bars,sessions,as_of,n):
    dates=session_window(sessions,as_of,n)
    if dates is None:return None,"calendar_or_session_coverage"
    values=[]
    for d in dates:
        b=bars.get(d,{})
        p=v1.numeric(b.get("close"));split=v1.numeric(b.get("split"))
        if p is None or p<=0:return None,"close_coverage"
        if split is None or split!=0:return None,"split_basis_unverified"
        values.append(p)
    return (dates,values),None


def technical_from_cache(bars,sessions,as_of):
    """Compute explicit shadow RSI (scanner pandas fallback) and SMA200 from
    complete split-free raw close history. Not certification of scanner inputs."""
    result,reason=complete_closes(bars,sessions,as_of,200)
    if result is None:return {"status":"UNKNOWN","reason":reason}
    dates,values=result
    diffs=[b-a for a,b in zip(values,values[1:])]
    gain=max(diffs[0],0);loss=max(-diffs[0],0)
    for x in diffs[1:]:
        gain=(gain*13+max(x,0))/14
        loss=(loss*13+max(-x,0))/14
    if loss==0:return {"status":"UNKNOWN","reason":"rsi_undefined_under_reference_method"}
    return {"status":"COMPLETE","price_session":dates[-1],"price":values[-1],
            "ma200":statistics.fmean(values),"rsi14":100-100/(1+gain/loss),
            "method":"split_free_raw_200_session_sma_and_wilder_ewm_rsi14"}


def risk_score(bars,sessions,as_of):
    """Independent 20-return pre-alert market-price risk proxy (not full risk)."""
    result,reason=complete_closes(bars,sessions,as_of,21)
    if result is None:return {"score":None,"band":"UNKNOWN","reason":reason}
    dates,values=result
    returns=[math.log(b)-math.log(a) for a,b in zip(values,values[1:])]
    vol=statistics.stdev(returns)*math.sqrt(252)*100
    peak=values[0];draw=0.0
    for p in values:
        peak=max(peak,p);draw=max(draw,(peak-p)/peak*100)
    vp=0 if vol<20 else 30 if vol<35 else 60
    dp=0 if draw<5 else 20 if draw<10 else 40
    score=vp+dp
    return {"score":score,"band":"LOW" if score<30 else "ELEVATED" if score<70 else "HIGH",
            "volatility_points":vp,"drawdown_points":dp,"annualized_volatility_pct":round(vol,4),
            "prior_peak_to_trough_pct":round(draw,4),"last_session":dates[-1],"return_observations":20}


def nondividend_candidate(row,evidence,snapshot_time,sessions,risk):
    """Proposed separate lane; all gates must pass, unknown is never a candidate."""
    stamp=v1.timestamp(snapshot_time);today=stamp.astimezone(ET).date()
    price=price_quality(row,evidence,snapshot_time,sessions)
    dividend=dividend_quality(row,evidence,snapshot_time,POLICY["reference_dividend_window_days"])["status"]
    gates={}
    gates["price_freshness"]=True if price["status"]=="FRESH" else None
    gates["confirmed_nonpayer"]=True if dividend=="CONFIRMED_NONPAYER" else False if dividend.startswith("VERIFIED_FORWARD") else None
    same_symbol=evidence.get("symbol")==row.get("symbol")
    m=evidence.get("membership",{}) if same_symbol else {}
    gates["index_membership"]=m.get("included") if evidence_current(m,stamp) and type(m.get("included")) is bool else None
    tech=tech_values(evidence) if price["status"]=="FRESH" else None
    gates["technical_pullback"]=((tech[0]-tech[1])/tech[1]*100>=5 and 35<=tech[2]<38) if tech else None
    score=v1.numeric(risk.get("score"))
    gates["price_risk"]=score<=40 if score is not None and 0<=score<=100 and risk.get("last_session")==price["expected_session"] and price["expected_session"] is not None else None
    f=evidence.get("fundamentals",{}) if same_symbol else {}
    period=optional_day(f.get("period_end"))
    financial_valid=False
    if evidence_current(f,stamp,30) and period and timedelta(0)<=today-period<=timedelta(days=150) and f.get("currency")=="USD":
        try:
            published=v1.timestamp(f.get("published_at"))
            financial_valid=period<=published.date() and published<=v1.timestamp(f.get("verified_at"))<=stamp
        except ValueError:pass
    fcf,op,vol=(v1.numeric(f.get(k)) for k in ("fcf_ttm","operating_income_ttm","avg_dollar_volume_20d"))
    gates["financial_quality"]=fcf>0 and op>0 if financial_valid and fcf is not None and op is not None else None
    gates["liquidity"]=vol>=20000000 if financial_valid and vol is not None and price["expected_session"] is not None and f.get("liquidity_session")==price["expected_session"] and source_ref(f.get("liquidity_source")) else None
    events=evidence.get("events",{}) if same_symbol else {}
    earnings=optional_day(events.get("earnings_date"))
    events_valid=evidence_current(events,stamp)
    gates["earnings_clear"]=(earnings-today).days>=8 if events_valid and earnings and earnings>=today else None
    gates["adverse_catalyst_clear"]=not events["material_adverse"] if events_valid and type(events.get("material_adverse")) is bool else None
    failed=[k for k,v in gates.items() if v is False]
    unknown=[k for k,v in gates.items() if v is None]
    return {"strategy_id":POLICY["nondividend"]["strategy_id"],
            "status":"NOT_ELIGIBLE" if failed else "UNKNOWN" if unknown else "SHADOW_ELIGIBLE",
            "gates":gates,"failed":failed,"unknown":unknown}


def prepare_scan_evidence(rows,evidence,bars,sessions,snapshot_time,cache_sha):
    """Reuse a cache only with symbol-specific, point-in-time provenance.

    A later historical download is not evidence that a scanner had that
    observation when it ran. Missing proof stays unknown.
    """
    stamp=v1.timestamp(snapshot_time)
    today=stamp.astimezone(ET).date().isoformat()
    prior=session_window(sessions,today,1)
    effective={};risks={}
    if not isinstance(evidence,dict) or set(evidence)-{r["symbol"] for r in rows}:
        raise ValueError("Evidence outside observed universe")
    for row in rows:
        symbol=row["symbol"]
        supplied=evidence.get(symbol,{})
        if not isinstance(supplied,dict):
            raise ValueError("Invalid symbol evidence")
        e=dict(supplied)
        proof=e.get("cache_observation",{})
        risk={"score":None,"band":"UNKNOWN","reason":"cache_observation_provenance_unavailable"}
        valid=False
        if (prior and e.get("symbol")==symbol and isinstance(proof,dict) and
                isinstance(cache_sha,str) and re.fullmatch(r"[0-9a-f]{64}",cache_sha) and
                proof.get("bars_sha256")==cache_sha and proof.get("symbol")==symbol and
                proof.get("price_session")==prior[-1] and source_ref(proof.get("source"))):
            try:
                observed_at=v1.timestamp(proof.get("observed_at"))
                valid=datetime.combine(day(prior[-1]),time(16),ET)<=observed_at<=stamp
            except ValueError:
                pass
        if valid:
            symbol_bars=bars.get(symbol,{})
            risk=risk_score(symbol_bars,sessions,today)
            if not e.get("price_session"):
                tech=technical_from_cache(symbol_bars,sessions,today)
                if tech["status"]=="COMPLETE":
                    e.update({k:tech[k] for k in ("price_session","price","ma200","rsi14")})
                    e["price_source"]=proof["source"]
                    e["observed_at"]=proof["observed_at"]
        if e:effective[symbol]=e
        risks[symbol]=risk
    return effective,risks


def state_risk_report(state,bars,sessions,registered_at):
    """Retrospective pre-alert price-risk estimates, not actual live scores."""
    scored=v1.build_report(state,registered_at)
    signals={};groups={c:{b:[] for b in ("LOW","ELEVATED","HIGH","UNKNOWN")}
                        for c in ("HISTORICAL","PROSPECTIVE")}
    for item in scored["signals"]:
        key=item["signal_key"];record=state["records"][key]
        entry=record["entry"];symbol=entry["symbol"]
        alert_day=v1.timestamp(entry["alerted_at"]).astimezone(ET).date().isoformat()
        risk=risk_score(bars.get(symbol,{}),sessions,alert_day)
        signals[key]={"symbol":symbol,"record_status":record["status"],"cohort":item["cohort"],
                      "opportunity_score":item["score"],"opportunity_priority":item["priority"],**risk}
        groups[item["cohort"]][risk["band"]].append({"status":record["status"],"result":record.get("result") or {}})
    return {"basis":"RETROSPECTIVE_PRE_ALERT_PRICE_BARS",
            "signals":signals,"cohorts":{c:{b:v1.metrics(rs) for b,rs in by_band.items()}
                                        for c,by_band in groups.items()}}


def factor_ablation(state,registered_at):
    """Remove exactly one component, normalize remaining weights. Same complete
    cohort and threshold; comparative evidence, not causal attribution."""
    baseline=v1.build_report(state,registered_at)
    output={}
    for cohort in ("HISTORICAL","PROSPECTIVE"):
        selected=[x for x in baseline["signals"] if x["cohort"]==cohort]
        known=[dict(x,result=state["records"][x["signal_key"]].get("result") or {}) for x in selected if x["score"] is not None]
        base_ids={r["signal_key"] for r in known if r["score"]>=70}
        def compare(ids):
            chosen=[r for r in known if r["signal_key"] in ids]
            omitted=[r for r in known if r["signal_key"] not in ids]
            missed=v1.metrics(omitted)
            return {"selected":v1.metrics(chosen),"not_selected":missed,
                    "added":len(ids-base_ids),"removed":len(base_ids-ids),
                    "missed_positive_total":missed["positive_total"]}
        base=compare(base_ids)
        without={}
        for factor,weight in v1.POLICY["weights"].items():
            ids={r["signal_key"] for r in known if 100*(r["score"]-r["factors"][factor]["points"])>=70*(100-weight)}
            c=compare(ids)
            a=c["selected"]["median_net_pct_assumed_0_20"];b=base["selected"]["median_net_pct_assumed_0_20"]
            c["median_net_delta_pp"]=round(a-b,4) if a is not None and b is not None else None
            without[factor]=c
        output[cohort]={"common_complete_records":len(known),"unknown_score_records":len(selected)-len(known),
                        "baseline":base,"without":without}
    return output


def verified_file(path,sha):
    path=Path(path)
    if path.stat().st_size>MAX_INPUT:raise ValueError("Input exceeds size limit")
    raw=path.read_bytes()
    if len(raw)>MAX_INPUT or hashlib.sha256(raw).hexdigest()!=sha:
        raise ValueError("Input checksum mismatch")
    return raw


def parse_cache(raw):
    """Existing P1 Yahoo multi-header CSV, close and split columns only."""
    lines=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
    fields,symbols,marker=next(lines),next(lines),next(lines)
    if len(fields)!=len(symbols) or fields[0]!="Price" or symbols[0]!="Ticker" or marker[0]!="Date":
        raise ValueError("Unexpected P1 cache schema")
    pairs=list(zip(fields[1:],symbols[1:]))
    if len(set(pairs))!=len(pairs):raise ValueError("Duplicate cache columns")
    columns=[(i,s,"close" if k=="Close" else "split") for i,(k,s) in enumerate(pairs,1) if k in {"Close","Stock Splits"}]
    bars={};seen=set()
    for row in lines:
        if len(row)!=len(fields):raise ValueError("Invalid cache row")
        d=day(row[0]).isoformat()
        if d in seen:raise ValueError("Duplicate cache date")
        seen.add(d)
        for i,s,k in columns:
            bars.setdefault(s,{}).setdefault(d,{})[k]=v1.numeric(row[i])
    return bars


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar",required=True);parser.add_argument("--calendar-sha256",required=True)
    parser.add_argument("--bars");parser.add_argument("--bars-sha256")
    sub=parser.add_subparsers(dest="mode",required=True)
    a=sub.add_parser("state");a.add_argument("--state",required=True);a.add_argument("--state-sha256",required=True)
    a.add_argument("--registered-at",required=True)
    b=sub.add_parser("scan");b.add_argument("--scan-report",required=True);b.add_argument("--scan-report-sha256",required=True)
    b.add_argument("--snapshot-time",required=True);b.add_argument("--evidence");b.add_argument("--evidence-sha256")
    b.add_argument("--rsi-threshold",type=float,default=38);b.add_argument("--window-days",type=int,default=21)
    b.add_argument("--batch-limit",type=int,default=25);b.add_argument("--cursor",default="")
    args=parser.parse_args()
    cal=json.loads(verified_file(args.calendar,args.calendar_sha256))
    sessions=cal["sessions"] if isinstance(cal,dict) else cal
    if bool(args.bars)!=bool(args.bars_sha256):raise ValueError("Cache and checksum must be paired")
    bars=parse_cache(verified_file(args.bars,args.bars_sha256)) if args.bars else {}
    out={"schema_version":1,"policy":POLICY,"policy_sha256":v1.digest(v1.canonical(POLICY)),
         "input_hashes":{"calendar":args.calendar_sha256,"bars":args.bars_sha256}}
    if args.mode=="state":
        state=json.loads(verified_file(args.state,args.state_sha256))
        out["input_hashes"]["state"]=args.state_sha256
        out["registered_at"]=v1.timestamp(args.registered_at).isoformat();out["as_of"]=state["as_of"]
        out["factor_ablation"]=factor_ablation(state,args.registered_at)
        out["risk"]=state_risk_report(state,bars,sessions,args.registered_at)
    else:
        if bool(args.evidence)!=bool(args.evidence_sha256):raise ValueError("Evidence and checksum must be paired")
        rows=list(csv.DictReader(io.StringIO(verified_file(args.scan_report,args.scan_report_sha256).decode("utf-8-sig"),newline="")))
        evidence=json.loads(verified_file(args.evidence,args.evidence_sha256)) if args.evidence else {}
        out["input_hashes"].update(scan_report=args.scan_report_sha256,evidence=args.evidence_sha256)
        out["snapshot_time"]=v1.timestamp(args.snapshot_time).isoformat()
        effective,risks=prepare_scan_evidence(rows,evidence,bars,sessions,args.snapshot_time,args.bars_sha256)
        out["coverage"]=coverage(rows,effective,args.snapshot_time,sessions,args.rsi_threshold,args.window_days,args.batch_limit,args.cursor)
        out["risk"]=risks
        out["nondividend"]={}
        for row in rows:
            symbol=row["symbol"]
            out["nondividend"][symbol]=nondividend_candidate(row,effective.get(symbol,{}),args.snapshot_time,sessions,risks[symbol])
        out["nondividend_counts"]=dict(Counter(x["status"] for x in out["nondividend"].values()))
    print(json.dumps(out,indent=2,sort_keys=True,allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
