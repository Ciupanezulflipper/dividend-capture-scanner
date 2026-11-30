import unittest
from datetime import date
import pandas as pd
from tools.dqp_performance_evaluator import evaluate_signal, price_basis_blocks, fetch_market_bundle
from unittest.mock import patch

class CalendarAndProviderTests(unittest.TestCase):
    def setUp(self):
        self.sessions=pd.bdate_range("2026-09-04",periods=26).difference(pd.DatetimeIndex(["2026-09-07"]))
        self.cutoff=self.sessions[20].date()
        self.entry=dict(symbol="AAA",alerted_at="2026-09-07T14:30:00+00:00",price=100.,ex_date="2026-09-30",dividend_yield_pct=2.)
        self.price=pd.Series([100.]+[104.]*(len(self.sessions)-1),index=self.sessions)
        self.zero=pd.Series(0.,index=self.sessions)
    def test_calendar_holiday_anchor_and_exact_completed_t20(self):
        r=evaluate_signal(self.entry,self.price,self.price,self.zero,True,self.cutoff,sessions=self.sessions,spy_dividends=self.zero)
        self.assertEqual(r["signal_trading_date"],"2026-09-04")
        self.assertEqual(r["t20_date"],str(self.cutoff))
        self.assertEqual(r["evaluation_status"],"OK")
        self.assertIn("NON_SESSION_ALERT",r["source_quality_flags"])
    def test_missing_session_does_not_shift_endpoint(self):
        r=evaluate_signal(self.entry,self.price.drop(self.sessions[4]),self.price,self.zero,True,self.cutoff,sessions=self.sessions)
        self.assertEqual(r["evaluation_status"],"ERROR")
        self.assertIsNone(r["t20_date"])
        self.assertIsNotNone(r["t3_return_pct"])
        self.assertIsNone(r["t5_return_pct"])
    def test_calendar_pending_even_with_future_bars(self):
        r=evaluate_signal(self.entry,self.price,self.price,self.zero,True,self.sessions[19].date(),sessions=self.sessions)
        self.assertEqual(r["evaluation_status"],"PENDING")
        self.assertIsNone(r["t20_return_pct"])
    def test_split_and_alert_basis(self):
        e=dict(self.entry,alerted_at="2026-09-08T14:30:00+00:00")
        h={"a":e}
        low=pd.Series(99.,index=self.sessions); high=pd.Series(101.,index=self.sessions)
        split=self.zero.copy(); split.iloc[4]=2.
        self.assertEqual(price_basis_blocks(h,{"AAA":split},{"AAA":low},{"AAA":high},self.sessions,self.cutoff),{"AAA":"split_basis_unverified"})
        self.assertEqual(price_basis_blocks(h,{"AAA":self.zero},{"AAA":low},{"AAA":high},self.sessions,self.cutoff),{})
        e["price"]=200.
        self.assertEqual(price_basis_blocks(h,{"AAA":self.zero},{"AAA":low},{"AAA":high},self.sessions,self.cutoff),{"AAA":"alert_price_outside_observed_range"})
    def test_one_batch_with_corporate_actions(self):
        idx=pd.bdate_range("2026-09-04",periods=3)
        frame=pd.DataFrame({(name,sym):[100.,101.,102.] if name in ("Close","High","Low") else [0.,0.,0.] for name in ("Close","High","Low","Dividends","Stock Splits") for sym in ("AAA","SPY")},index=idx)
        with patch("tools.dqp_performance_evaluator.yf.download",return_value=frame) as download:
            _,p,d,s,_,_=fetch_market_bundle(["AAA"],date(2026,9,4),date(2026,9,8))
            self.assertEqual(set(p),{"AAA","SPY"})
            self.assertEqual(set(d),{"AAA","SPY"})
            self.assertEqual(set(s),{"AAA","SPY"})
            download.assert_called_once()
            self.assertFalse(download.call_args.kwargs["auto_adjust"])
            self.assertTrue(download.call_args.kwargs["actions"])
            self.assertEqual(download.call_args.kwargs["end"],"2026-09-09")

if __name__=="__main__": unittest.main()
