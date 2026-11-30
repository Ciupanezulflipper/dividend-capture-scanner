import unittest
from datetime import date
import pandas as pd

from tools.dqp_swing_lifecycle import simulate_trade, summarize, Scenario, SCENARIOS


class SwingTests(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2026-01-05", periods=21)
        self.anchor = self.days[0]
        self.entry = dict(symbol="AAA", price=100., alerted_at="2026-01-05T15:00:00+00:00")
        self.base = dict(symbol="AAA", evaluation_status="OK", signal_trading_date="2026-01-05", source_quality_flags="", notes="")
        self.bars = pd.DataFrame({"Open":100., "High":101., "Low":99., "Close":100., "Dividends":0., "Stock Splits":0.}, index=self.days)
        self.spy = self.bars.copy()
        self.target = Scenario("target3", 3., None)
        self.stop = Scenario("target3_stop5", 3., 5.)

    def trade(self, scenario=None, cutoff=None, base=None, bars=None):
        return simulate_trade(self.entry, base or self.base, self.bars if bars is None else bars, self.spy,
                              self.days, cutoff or self.days[-1].date(), scenario or self.target, cost_pct=.2)

    def bar(self, i, o,h,l,c,d=0.):
        self.bars.loc[self.days[i], ["Open","High","Low","Close","Dividends"]] = [o,h,l,c,d]

    def test_target_touch_exit_records_actual_observation_and_cost(self):
        self.bar(2,101.,104.,100.,102.,.5)
        r=self.trade()
        self.assertEqual(r["status"],"CLOSED")
        self.assertEqual(r["exit_reason"],"TARGET")
        self.assertEqual(r["exit_date"],str(self.days[2].date()))
        self.assertEqual(r["holding_sessions"],2)
        self.assertEqual(r["target_price"],103.)
        self.assertEqual(r["exit_price"],103.)
        self.assertEqual(r["observed_high"],104.)
        self.assertEqual(r["observed_close"],102.)
        self.assertEqual(r["first_target_touch_date"],r["exit_date"])
        self.assertEqual(r["dividend_cash_per_share"],.5)
        self.assertAlmostEqual(r["net_return_pct"],3.3)
        self.assertAlmostEqual(r["net_pnl_per_1000"],33.)

    def test_gap_stop_fills_at_worse_open(self):
        self.bar(1,90.,94.,89.,92.)
        r=self.trade(self.stop)
        self.assertEqual(r["status"],"CLOSED")
        self.assertEqual(r["exit_reason"],"STOP_GAP")
        self.assertEqual(r["exit_price"],90.)
        self.assertEqual(r["first_stop_touch_date"],r["exit_date"])
        self.assertAlmostEqual(r["net_return_pct"],-10.2)

    def test_same_bar_both_touched_stop_first(self):
        self.bar(1,100.,104.,94.,102.)
        r=self.trade(self.stop)
        self.assertEqual(r["status"],"CLOSED")
        self.assertEqual(r["exit_reason"],"STOP")
        self.assertTrue(r["ambiguous_bar"])
        self.assertEqual(r["exit_price"],95.)
        self.assertIsNone(r["first_target_touch_date"])

    def test_open_target_precedes_intraday_stop(self):
        self.bar(1,104.,105.,94.,96.)
        r=self.trade(self.stop)
        self.assertEqual(r["status"],"CLOSED")
        self.assertEqual(r["exit_reason"],"TARGET_GAP")
        self.assertFalse(r["ambiguous_bar"])
        self.assertEqual(r["exit_price"],103.)

    def test_time_exit_and_dividend_window(self):
        self.bar(0,100.,105.,98.,100.,2.)
        self.bar(20,99.,100.,97.,98.,1.)
        r=self.trade()
        self.assertEqual(r["status"],"CLOSED")
        self.assertEqual(r["exit_reason"],"TIME")
        self.assertEqual(r["holding_sessions"],20)
        self.assertEqual(r["exit_price"],98.)
        self.assertEqual(r["dividend_cash_per_share"],1.)
        self.assertAlmostEqual(r["net_return_pct"],-1.2)

    def test_immature_open_and_immature_target_separate(self):
        base=dict(self.base,evaluation_status="PENDING")
        cutoff=self.days[2].date()
        self.bar(3,104.,105.,103.,104.)
        r=self.trade(cutoff=cutoff,base=base)
        self.assertEqual(r["status"],"OPEN")
        self.assertIsNone(r["exit_price"])
        self.assertIsNone(r["net_return_pct"])
        self.bar(2,101.,104.,100.,102.)
        closed=self.trade(cutoff=cutoff,base=base)
        self.assertEqual(closed["status"],"CLOSED")
        self.assertEqual(closed["maturity"],"PENDING")
        s=summarize([closed,r])
        self.assertEqual(s["mature_closed"],0)
        self.assertEqual(s["immature_closed"],1)
        self.assertEqual(s["immature_open"],1)
        self.assertIsNone(s["mean_net_return_pct"])

    def test_missing_bar_before_exit_is_error(self):
        self.bar(2,101.,104.,100.,102.)
        r=self.trade(bars=self.bars.drop(self.days[1]))
        self.assertEqual(r["status"],"DATA_ERROR")
        self.assertIsNone(r["net_return_pct"])

    def test_missing_dividend_does_not_invent_profit(self):
        self.bar(1,101.,104.,100.,102.,float("nan"))
        r=self.trade()
        self.assertEqual(r["status"],"CLOSED")
        self.assertEqual(r["exit_price"],103.)
        self.assertIsNone(r["net_return_pct"])

    def test_excluded_baseline_preserved(self):
        r=self.trade(base=dict(self.base,evaluation_status="ERROR",notes="price_basis_unverified"))
        self.assertEqual(r["status"],"EXCLUDED")
        self.assertEqual(r["notes"],"price_basis_unverified")

    def test_benchmark_uses_exact_exit_session(self):
        self.bar(2,101.,104.,100.,102.)
        self.spy.loc[self.days[2],"Close"]=102.
        self.spy.loc[self.days[2],"Dividends"]=1.
        self.spy.loc[self.days[-1],"Close"]=130.
        r=self.trade()
        self.assertEqual(r["status"],"CLOSED")
        self.assertAlmostEqual(r["spy_total_return_pct"],3.)
        self.assertAlmostEqual(r["net_excess_vs_spy_pct"],-.2)

    def test_scenarios_are_fixed(self):
        self.assertEqual([(s.target_pct,s.stop_pct) for s in SCENARIOS],
                         [(None,None),(3.,None),(5.,None),(3.,3.),(3.,5.),(5.,3.),(5.,5.)])


if __name__=="__main__":
    unittest.main()
