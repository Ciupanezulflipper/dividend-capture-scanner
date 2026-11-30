import unittest
from datetime import date
import pandas as pd
from tools.dqp_performance_evaluator import evaluate_signal, build_summary, max_drawdown_pct

def bars(start, values):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)

def entry(symbol="AAA"):
    return dict(symbol=symbol, alerted_at="2026-09-14T14:00:00+00:00",
                price=100., ex_date="2026-10-01", dividend_yield_pct=2.)

class RegressionTests(unittest.TestCase):
    def test_only_mature_signals_in_target_denominator(self):
        immature=evaluate_signal(entry(), bars("2026-09-14",[100,104,104]),None,None,False,date(2026,9,16))
        mature=evaluate_signal(entry("BBB"),bars("2026-09-14",[100]+[99]*21),None,None,False,date(2026,11,30))
        s=build_summary([immature,mature])
        self.assertEqual(s["plus_3_hit_rate_pct"],0.)
        self.assertEqual(s["plus_5_hit_rate_pct"],0.)
    def test_errors_not_mature(self):
        error=evaluate_signal(entry(),None,None,None,False,date(2026,11,30))
        self.assertEqual(build_summary([error])["mature_t20_count"],0)
    def test_future_bars_cannot_enter_evaluation(self):
        s=bars("2026-09-14",[100,101,102]+[110]*19)
        r=evaluate_signal(entry(),s,s,None,False,date(2026,9,16))
        self.assertEqual(r["evaluation_status"],"PENDING")
        self.assertIsNone(r["t20_date"])
        self.assertEqual(r["plus_3_status"],"PENDING")
    def test_benchmark_same_start_and_end(self):
        stock=bars("2026-09-14",[100]+[104]*21)
        spy=bars("2026-09-11",[200]+[210]*21).drop(pd.Timestamp("2026-09-14"))
        r=evaluate_signal(entry(),stock,spy,None,False,date(2026,11,30))
        self.assertIsNone(r["spy_t20_return_pct"])
        self.assertIsNone(r["excess_t20_return_pct"])
        spy=bars("2026-09-14",[200]+[210]*19+[220,230])
        r=evaluate_signal(entry(),stock,spy,None,False,date(2026,11,30))
        self.assertEqual(r["spy_t20_return_pct"],10.)
    def test_drawdown_never_positive(self):
        self.assertEqual(max_drawdown_pct(bars("2026-09-15",[104]*20),date(2026,9,14),100),0.)
    def test_missing_yield_flag(self):
        e=entry(); del e["dividend_yield_pct"]
        r=evaluate_signal(e,bars("2026-09-14",[100]*22),None,None,False,date(2026,11,30))
        self.assertIn("SOURCE_DATA_QUALITY_WARNING",r["source_quality_flags"])
    def test_conflicting_same_date_dividends_are_unknown(self):
        d=pd.Series([1.,2.],index=[pd.Timestamp("2026-09-17")]*2)
        r=evaluate_signal(entry(),bars("2026-09-14",[100]*22),None,d,True,date(2026,11,30))
        self.assertIsNone(r["dividend_adjusted_t20_return_pct"])

if __name__=="__main__": unittest.main()
