"""Offline tests for the proposed delivered-signal shadow score."""
import copy
import hashlib
import unittest
from tools import dqp_shadow_scoring as s

def entry(**kw):
    e=dict(symbol="AAA",alerted_at="2026-12-16T15:00:00+00:00",
           ex_date="2026-12-24",days_away=8,price=106,ma=100,rsi=36,
           dividend_yield_pct=3.1)
    e.update(kw)
    return e

def record(e,status="FROZEN",total=2.0,excess=1.0):
    return {"entry":e,"status":status,"result":{
        "dividend_adjusted_t20_return_pct":str(total),
        "excess_dividend_adjusted_t20_return_pct":str(excess),
        "max_drawdown_pct_t20":"-2.0",
        "plus_3_status":"OK","plus_5_status":"NOT_REACHED_T20"
    } if status=="FROZEN" else None}

def state(*rs):
    return {"as_of":"2027-02-01","records":{
        hashlib.sha1(f'{r["entry"]["symbol"]}:{r["entry"]["ex_date"]}'.encode()).hexdigest()[:12]:r for r in rs}}

class ShadowScoreTests(unittest.TestCase):
    def score(self,e):
        self.assertTrue(hasattr(s,"score_entry"),"shadow scoring not implemented")
        return s.score_entry(e)

    def test_explainable_maximum(self):
        r=self.score(entry())
        self.assertEqual(r["score"],100)
        self.assertEqual(r["priority"],"PRIORITIZE")
        self.assertEqual({k:v["points"] for k,v in r["factors"].items()},
                         {"ex_date_timing":40,"ma200_distance":30,"rsi":20,"yield":10})

    def test_less_favorable_is_not_a_production_rejection(self):
        r=self.score(entry(days_away=21,price=103,rsi=30,dividend_yield_pct=1.5))
        self.assertEqual(r["score"],25)
        self.assertEqual(r["priority"],"DEPRIORITIZE")
        self.assertEqual(r["factors"]["ma200_distance"]["points"],15)

    def test_missing_is_unknown_not_zero(self):
        e=entry(); del e["dividend_yield_pct"]
        r=self.score(e)
        self.assertIsNone(r["score"])
        self.assertEqual(r["priority"],"UNKNOWN")
        self.assertIsNone(r["factors"]["yield"]["points"])

    def test_boundaries_and_invalid_inputs(self):
        self.assertEqual(self.score(entry(days_away=14,price=105,rsi=35))["score"],100)
        self.assertEqual(self.score(entry(days_away=15))["factors"]["ex_date_timing"]["points"],0)
        self.assertEqual(self.score(entry(days_away=6))["factors"]["ex_date_timing"]["points"],0)
        for e in (entry(ma=0),entry(rsi=101),entry(days_away=True),entry(dividend_yield_pct=float("nan"))):
            self.assertIsNone(self.score(e)["score"])

    def test_report_separates_historical_from_future_and_excluded(self):
        historical=record(entry(symbol="OLD",alerted_at="2026-12-15T15:00:00+00:00"),total=20)
        winner=record(entry(symbol="NEW"),total=2,excess=1)
        loser=record(entry(symbol="LOW",days_away=21,price=103,rsi=30,dividend_yield_pct=1),total=-3,excess=-1)
        pending=record(entry(symbol="PEND"),"ACTIVE")
        excluded=record(entry(symbol="EXCL"),"EXCLUDED")
        original=state(historical,winner,loser,pending,excluded)
        saved=copy.deepcopy(original)
        self.assertTrue(hasattr(s,"build_report"),"shadow report not implemented")
        r=s.build_report(original,"2026-12-16T00:00:00+00:00")
        self.assertEqual(original,saved)
        self.assertEqual(r["cohorts"]["HISTORICAL"]["all"]["mature"],1)
        p=r["cohorts"]["PROSPECTIVE"]
        self.assertEqual(p["all"]["records"],4)
        self.assertEqual(p["all"]["mature"],2)
        self.assertEqual(p["all"]["active"],1)
        self.assertEqual(p["all"]["excluded"],1)
        self.assertEqual(p["priorities"]["PRIORITIZE"]["positive_total"],1)
        self.assertEqual(p["priorities"]["DEPRIORITIZE"]["positive_total"],0)
        self.assertEqual(p["all"]["median_total_pct"],-.5)
        self.assertEqual(p["all"]["median_net_pct_assumed_0_20"],-.7)

    def test_no_outcome_leakage(self):
        e=entry()
        a=self.score(e)
        e["result"]={"dividend_adjusted_t20_return_pct":99}
        self.assertEqual(a,self.score(e))

    def test_registered_at_requires_timezone(self):
        self.assertTrue(hasattr(s,"build_report"),"shadow report not implemented")
        with self.assertRaises(ValueError):
            s.build_report(state(),"2026-12-16")
