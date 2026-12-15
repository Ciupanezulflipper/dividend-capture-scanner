"""Offline contracts for the five additional DQP shadow improvements."""
import copy
import hashlib
import unittest
from datetime import date,timedelta
from tools import dqp_shadow_research as r

SCAN="2026-12-15T15:00:00+00:00"
SESSIONS=["2026-12-11","2026-12-14","2026-12-15"]
def row(symbol="AAA",**kw):
    d=dict(symbol=symbol,scan_date="2026-12-15",price="106",ma200="100",rsi14="36",
           ex_date="",reason_category="no_ex_date_available",signal_passed="false")
    d.update(kw);return d

def evidence(**kw):
    d=dict(symbol="AAA",price_session="2026-12-14",price="106",ma200="100",rsi14="36",
           price_source="https://example.test/quotes",observed_at="2026-12-15T14:00:00+00:00",
           dividend={"status":"NONPAYER","source":"https://example.test/issuer","verified_at":"2026-12-14T20:00:00+00:00"},
           membership={"included":True,"source":"https://example.test/index","verified_at":"2026-12-14T20:00:00+00:00"},
           fundamentals={"fcf_ttm":100,"operating_income_ttm":200,"avg_dollar_volume_20d":25000000,
                         "source":"https://example.test/filing","verified_at":"2026-12-14T20:00:00+00:00",
                         "period_end":"2026-09-30","published_at":"2026-11-01T12:00:00+00:00",
                         "currency":"USD","liquidity_session":"2026-12-14","liquidity_source":"https://example.test/volume"},
           events={"earnings_date":"2027-01-15","material_adverse":False,
                   "source":"https://example.test/events","verified_at":"2026-12-14T20:00:00+00:00"})
    d.update(kw);return d

def bars():
    days=[(date(2026,11,1)+timedelta(days=i)).isoformat() for i in range(22)]
    return days, {day:{"close":100+i*.2,"split":0} for i,day in enumerate(days)}

class ResearchTests(unittest.TestCase):
    def setUp(self):
        for name in ("price_quality","dividend_quality","coverage","risk_score","nondividend_candidate","factor_ablation"):
            self.assertTrue(callable(getattr(r,name,None)), "Research interface not implemented: "+name)

    def test_price_freshness_requires_observation_not_report_date(self):
        self.assertEqual(r.price_quality(row(),{},SCAN,SESSIONS)["status"],"UNKNOWN")
        self.assertEqual(r.price_quality(row(),evidence(),SCAN,SESSIONS)["status"],"FRESH")
        self.assertEqual(r.price_quality(row(),evidence(price_session="2026-12-11"),SCAN,SESSIONS)["status"],"STALE")
        self.assertEqual(r.price_quality(row(),evidence(price_session="2026-12-15"),SCAN,SESSIONS)["status"],"INVALID")
        self.assertEqual(r.price_quality(row(),evidence(observed_at="2026-12-15T16:00:00+00:00"),SCAN,SESSIONS)["status"],"INVALID")

    def test_dividend_missing_not_nonpayer_and_conflicting_issuer(self):
        self.assertEqual(r.dividend_quality(row(),{},SCAN,30)["status"],"UNKNOWN")
        self.assertEqual(r.dividend_quality(row(),evidence(),SCAN,30)["status"],"CONFIRMED_NONPAYER")
        a=evidence(dividend={"status":"DECLARED","ex_date":"2026-12-25","source":"https://example.test/ir","verified_at":"2026-12-14T20:00:00+00:00"})
        self.assertEqual(r.dividend_quality(row(ex_date="2026-12-24"),a,SCAN,30)["status"],"MISMATCH")
        self.assertEqual(r.dividend_quality(row(ex_date="2026-12-24"),evidence(),SCAN,30)["status"],"MISMATCH")
        self.assertEqual(r.dividend_quality(row(ex_date="2026-11-24"),{},SCAN,30)["status"],"PAST_UNVERIFIED")

    def test_coverage_denominator_and_bounded_rotating_plan(self):
        rows=[row(),row("BBB",price="",ma200="",rsi14=""),row("CCC",price="",ma200="",rsi14="")]
        q=r.coverage(rows,{"AAA":evidence()},SCAN,SESSIONS,38,30,1,"BBB")
        self.assertEqual(q["universe"],3)
        self.assertEqual(q["observed_technical"],1)
        self.assertEqual(q["verified_fresh_technical"],1)
        self.assertEqual(q["verified_technical_pass"],1)
        self.assertEqual(q["missing_or_unverified_technical"],2)
        self.assertEqual(q["technical_cache_fill_plan"],["CCC"])
        self.assertEqual(sum(q["price_status"].values()),3)
        self.assertEqual(sum(q["dividend_status"].values()),3)
        with self.assertRaises(ValueError): r.coverage(rows+[row()],{},SCAN,SESSIONS,38,30,1,"")

    def test_risk_uses_prior_completed_sessions_only(self):
        days,b=bars()
        low=r.risk_score(b,days,days[-1])
        self.assertEqual(low["score"],0)
        b[days[-1]]={"close":.01,"split":99}
        self.assertEqual(low,r.risk_score(b,days,days[-1]))
        b[days[0]]["split"]=2
        self.assertIsNone(r.risk_score(b,days,days[-1])["score"])
        del b[days[0]]
        self.assertIsNone(r.risk_score(b,days,days[-1])["score"])

    def test_risk_independent_from_opportunity(self):
        days,b=bars()
        b[days[10]]["close"]=70
        q=r.risk_score(b,days,days[-1])
        self.assertEqual(q["score"],100)
        self.assertEqual(q["band"],"HIGH")

    def test_exceptional_lane_requires_all_verified_inputs(self):
        days,b=bars()
        risk=r.risk_score(b,days,days[-1])
        # Synthetic risk fixture must use the same prior completed session.
        risk["last_session"]="2026-12-14"
        self.assertEqual(r.nondividend_candidate(row(),evidence(),SCAN,SESSIONS,risk)["status"],"SHADOW_ELIGIBLE")
        self.assertEqual(r.nondividend_candidate(row(),{},SCAN,SESSIONS,risk)["status"],"UNKNOWN")
        self.assertEqual(r.nondividend_candidate(row(),evidence(dividend={}),SCAN,SESSIONS,risk)["status"],"UNKNOWN")
        self.assertEqual(r.nondividend_candidate(row(),evidence(),SCAN,SESSIONS,{"score":None})["status"],"UNKNOWN")
        a=evidence(events={"earnings_date":"2026-12-18","material_adverse":False,"source":"https://example.test/ir","verified_at":"2026-12-14T20:00:00+00:00"})
        self.assertEqual(r.nondividend_candidate(row(),a,SCAN,SESSIONS,risk)["status"],"NOT_ELIGIBLE")

    def test_factor_ablation_common_cohort_and_no_mutation(self):
        def rec(sym,days,price,rsi,yield_,result,alert):
            entry=dict(symbol=sym,ex_date="2027-01-05",days_away=days,price=price,ma=100,rsi=rsi,dividend_yield_pct=yield_,alerted_at=alert)
            return hashlib.sha1(f'{sym}:2027-01-05'.encode()).hexdigest()[:12],{"entry":entry,"status":"FROZEN","result":{"dividend_adjusted_t20_return_pct":result,"excess_dividend_adjusted_t20_return_pct":result,"max_drawdown_pct_t20":-3}}
        old="2026-12-15T17:00:00+00:00";new="2026-12-17T17:00:00+00:00"
        state={"as_of":"2027-02-01","records":dict([rec("AAA",10,106,36,3,2,old),rec("BBB",21,106,36,3,4,old),rec("CCC",10,106,36,None,5,old),rec("DDD",10,106,36,3,-2,new)])}
        saved=copy.deepcopy(state)
        a=r.factor_ablation(state,"2026-12-16T00:00:00+00:00")
        self.assertEqual(state,saved)
        h=a["HISTORICAL"]
        self.assertEqual(h["common_complete_records"],2)
        self.assertEqual(h["unknown_score_records"],1)
        self.assertEqual(h["baseline"]["selected"]["mature"],1)
        self.assertEqual(h["without"]["ex_date_timing"]["selected"]["mature"],2)
        self.assertEqual(h["without"]["ex_date_timing"]["added"],1)
        self.assertEqual(h["without"]["ex_date_timing"]["missed_positive_total"],0)
        self.assertEqual(a["PROSPECTIVE"]["common_complete_records"],1)

    def test_fundamental_evidence_after_scan_is_not_valid(self):
        a=evidence()
        a["fundamentals"]["verified_at"]="2026-12-16T00:00:00+00:00"
        self.assertEqual(r.nondividend_candidate(row(),a,SCAN,SESSIONS,{"score":0,"last_session":"2026-12-14"})["status"],"UNKNOWN")


    def test_shared_cache_computes_technicals_without_current_session(self):
        days=[(date(2026,1,1)+timedelta(days=i)).isoformat() for i in range(201)]
        b={d:{"close":100+i*.05+(-1)**i,"split":0} for i,d in enumerate(days)}
        q=r.technical_from_cache(b,days,days[-1])
        self.assertEqual(q["status"],"COMPLETE")
        self.assertEqual(q["price_session"],days[-2])
        self.assertAlmostEqual(q["ma200"],sum(b[d]["close"] for d in days[:-1])/200)
        b[days[-1]]={"close":.01,"split":99}
        self.assertEqual(q,r.technical_from_cache(b,days,days[-1]))
        del b[days[0]]
        self.assertEqual(r.technical_from_cache(b,days,days[-1])["status"],"UNKNOWN")

    def test_nondividend_requires_current_liquidity_and_financial_period(self):
        a=evidence(); a["fundamentals"]["liquidity_session"]="2026-12-11"
        risk={"score":0,"last_session":"2026-12-14"}
        self.assertEqual(r.nondividend_candidate(row(),a,SCAN,SESSIONS,risk)["status"],"UNKNOWN")
        a=evidence(); a["fundamentals"]["period_end"]="2025-01-01"
        self.assertEqual(r.nondividend_candidate(row(),a,SCAN,SESSIONS,risk)["status"],"UNKNOWN")


    def test_scan_cache_requires_pre_snapshot_provenance_and_hash(self):
        self.assertTrue(callable(getattr(r,"prepare_scan_evidence",None)),"Cache handoff missing")
        days=[(date(2026,1,1)+timedelta(days=i)).isoformat() for i in range(201)]
        b={d:{"close":100+i*.05+(-1)**i,"split":0} for i,d in enumerate(days)}
        scan=days[-1]+"T15:00:00+00:00"
        rows=[row(scan_date=days[-1],price="",ma200="",rsi14="")]
        cache_hash="a"*64
        e={"AAA":{"symbol":"AAA","cache_observation":{"symbol":"AAA","source":"https://example.test/quotes",
             "bars_sha256":cache_hash,"price_session":days[-2],"observed_at":days[-1]+"T14:00:00+00:00"}}}
        saved=copy.deepcopy(e)
        effective,risks=r.prepare_scan_evidence(rows,e,{"AAA":b},days,scan,cache_hash)
        self.assertEqual(e,saved)
        self.assertEqual(r.price_quality(rows[0],effective["AAA"],scan,days)["status"],"FRESH")
        self.assertIsNotNone(risks["AAA"]["score"])
        for bad in ("b"*64,None):
            effective,risks=r.prepare_scan_evidence(rows,e,{"AAA":b},days,scan,bad)
            self.assertEqual(r.price_quality(rows[0],effective["AAA"],scan,days)["status"],"UNKNOWN")
            self.assertIsNone(risks["AAA"]["score"])
        e["AAA"]["cache_observation"]["observed_at"]=days[-1]+"T16:00:00+00:00"
        effective,risks=r.prepare_scan_evidence(rows,e,{"AAA":b},days,scan,cache_hash)
        self.assertIsNone(risks["AAA"]["score"])

    def test_reference_dividend_window_matches_source_default(self):
        self.assertEqual(r.POLICY["reference_dividend_window_days"],21)

    def test_state_risk_report_keeps_unknown_and_opportunity_separate(self):
        self.assertTrue(callable(getattr(r,"state_risk_report",None)),"Risk cohort report missing")
        days,b=bars()
        e={"symbol":"AAA","ex_date":"2026-12-01","alerted_at":days[-1]+"T15:00:00+00:00",
           "days_away":10,"price":106,"ma":100,"rsi":36,"dividend_yield_pct":3}
        key=hashlib.sha1(b"AAA:2026-12-01").hexdigest()[:12]
        s={"as_of":"2026-12-20","records":{key:{"entry":e,"status":"FROZEN","result":{
           "dividend_adjusted_t20_return_pct":2,"excess_dividend_adjusted_t20_return_pct":1,"max_drawdown_pct_t20":-3}}}}
        a=r.state_risk_report(s,{"AAA":b},days,"2026-12-16T00:00:00+00:00")
        self.assertEqual(a["signals"][key]["opportunity_score"],100)
        self.assertEqual(a["signals"][key]["score"],0)
        self.assertEqual(a["cohorts"]["HISTORICAL"]["LOW"]["mature"],1)
        a=r.state_risk_report(s,{},days,"2026-12-16T00:00:00+00:00")
        self.assertEqual(a["cohorts"]["HISTORICAL"]["UNKNOWN"]["mature"],1)
        self.assertEqual(a["signals"][key]["opportunity_score"],100)
