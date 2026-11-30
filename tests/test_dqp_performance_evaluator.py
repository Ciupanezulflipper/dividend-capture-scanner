#!/usr/bin/env python3
from __future__ import annotations

import copy
import unittest
from datetime import date
from unittest import mock

import pandas as pd

from tools.dqp_performance_evaluator import (
    build_summary,
    evaluate_history,
    evaluate_signal,
    fetch_market_data,
    first_target_hit,
    horizon_close,
    max_drawdown_pct,
    run,
)


def _bdate_series(start, n, values):
    idx = pd.bdate_range(start=start, periods=n)
    return pd.Series(values[:n], index=idx, dtype="float64")


def _entry(symbol="TGT", alerted_at="2027-01-05T14:00:00+00:00", price=100.0,
           ex_date="2027-02-01", dividend_yield_pct=2.0):
    return {
        "symbol": symbol, "alerted_at": alerted_at, "price": price,
        "ex_date": ex_date, "dividend_yield_pct": dividend_yield_pct,
        "days_away": 28, "ma": 95.0, "rsi": 35.0,
    }


class TradingDayIndexingTests(unittest.TestCase):
    def test_horizon_close_positions(self):
        # base date is the last bar on/before signal; 25 sessions follow it.
        series = _bdate_series("2027-01-05", 25, list(range(101, 126)))
        base = date(2027, 1, 4)  # falls before the series start (a Monday)
        d1, c1 = horizon_close(series, base, 1)
        d20, c20 = horizon_close(series, base, 20)
        self.assertEqual(c1, 101.0)
        self.assertEqual(c20, 120.0)
        self.assertEqual(d1, series.index[0].date())
        self.assertEqual(d20, series.index[19].date())


class Plus3Plus5Tests(unittest.TestCase):
    def test_plus_3_first_hit(self):
        # base_price 100; day 4 first reaches >=103
        values = [100, 101, 102, 103.5, 104]
        series = _bdate_series("2027-01-05", 25, values + [104] * 20)
        d, days, status = first_target_hit(series, date(2027, 1, 4), 100.0, 3.0, date(2027, 3, 1))
        self.assertEqual(status, "OK")
        self.assertEqual(days, 4)

    def test_plus_5_first_hit(self):
        values = [100, 101, 103, 104, 105.5]
        series = _bdate_series("2027-01-05", 25, values + [105.5] * 20)
        d, days, status = first_target_hit(series, date(2027, 1, 4), 100.0, 5.0, date(2027, 3, 1))
        self.assertEqual(status, "OK")
        self.assertEqual(days, 5)

    def test_not_reached_t20(self):
        # 25 flat/declining sessions, never hits +3%, all 20 needed sessions exist
        series = _bdate_series("2027-01-05", 25, [99] * 25)
        d, days, status = first_target_hit(series, date(2027, 1, 4), 100.0, 3.0, date(2027, 3, 1))
        self.assertIsNone(d)
        self.assertIsNone(days)
        self.assertEqual(status, "NOT_REACHED_T20")

    def test_recent_signal_pending(self):
        # only 2 sessions exist after signal, and little calendar time has passed
        series = _bdate_series("2027-01-05", 2, [99, 99])
        base = date(2027, 1, 4)
        as_of = date(2027, 1, 6)  # 2 days later: nowhere near mature
        d, days, status = first_target_hit(series, base, 100.0, 3.0, as_of)
        self.assertEqual(status, "PENDING")


class MaxDrawdownTests(unittest.TestCase):
    def test_max_drawdown_within_window(self):
        values = [98, 95, 90, 96, 99] + [100] * 20  # trough at 90 on day 3
        series = _bdate_series("2027-01-05", 25, values)
        dd = max_drawdown_pct(series, date(2027, 1, 4), 100.0)
        self.assertEqual(dd, -10.0)


class MissingBarTests(unittest.TestCase):
    def test_missing_price_data_is_error_not_zero(self):
        row = evaluate_signal(_entry(), None, None, None, False, date(2027, 3, 1))
        self.assertEqual(row["evaluation_status"], "ERROR")
        self.assertIsNone(row["t1_return_pct"])
        self.assertIsNone(row["t20_return_pct"])


class RawPriceUseTests(unittest.TestCase):
    def test_fetch_market_data_uses_auto_adjust_false(self):
        with mock.patch("tools.dqp_performance_evaluator.yf.download") as dl:
            df = pd.DataFrame()
            dl.return_value = df  # empty -> triggers per-symbol fallback too, that's fine
            fetch_market_data(["TGT"], date(2027, 3, 1))
            for call in dl.call_args_list:
                self.assertFalse(call.kwargs.get("auto_adjust", True))


class SpyAlignmentTests(unittest.TestCase):
    def test_spy_base_uses_last_bar_on_or_before_signal_date_independently(self):
        # SPY is missing a bar exactly on the stock's signal date (a contrived
        # gap); spy_base must fall back to the prior SPY session, not error out
        # or silently reuse the stock's own base date's price.
        stock_dates = pd.bdate_range("2027-01-04", periods=21)
        stock = pd.Series([100.0] + [103.0] * 20, index=stock_dates)

        spy_dates = stock_dates.delete(0)  # drop the first day only from SPY
        spy = pd.Series([200.0] * 20, index=spy_dates)

        entry = _entry(alerted_at="2027-01-04T20:00:00+00:00", price=100.0)
        row = evaluate_signal(entry, stock, spy, None, False, date(2027, 3, 1))
        self.assertEqual(row["t20_return_pct"], 3.0)
        # SPY had no bar on/before 2027-01-04 in this contrived series -> unavailable
        self.assertIsNone(row["spy_t20_return_pct"])
        self.assertIn("spy_data_unavailable", row["notes"])


class DividendTests(unittest.TestCase):
    def test_dividend_added_exactly_once(self):
        series = _bdate_series("2027-01-04", 26, [100.0] + [110] * 25)  # signal bar + 25 sessions at +10%
        divs = pd.Series([1.5], index=[pd.Timestamp("2027-01-10")])
        entry = _entry(price=100.0, alerted_at="2027-01-04T14:00:00+00:00")
        row = evaluate_signal(entry, series, None, divs, True, date(2027, 3, 1))
        self.assertEqual(row["t20_return_pct"], 10.0)
        self.assertEqual(row["dividend_adjusted_t20_return_pct"], 11.5)

    def test_duplicate_dividend_entry_not_double_counted(self):
        series = _bdate_series("2027-01-04", 26, [100.0] + [110] * 25)
        same_day = pd.Timestamp("2027-01-10")
        divs = pd.Series([1.5, 1.5], index=[same_day, same_day])
        entry = _entry(price=100.0, alerted_at="2027-01-04T14:00:00+00:00")
        row = evaluate_signal(entry, series, None, divs, True, date(2027, 3, 1))
        self.assertEqual(row["dividend_adjusted_t20_return_pct"], 11.5)

    def test_missing_dividend_data_leaves_no_invented_return(self):
        series = _bdate_series("2027-01-04", 26, [100.0] + [110] * 25)
        entry = _entry(price=100.0, alerted_at="2027-01-04T14:00:00+00:00")
        row = evaluate_signal(entry, series, None, None, False, date(2027, 3, 1))
        self.assertIsNone(row["dividend_adjusted_t20_return_pct"])
        self.assertIn("dividend_data_unavailable", row["notes"])


class DataQualityWarningTests(unittest.TestCase):
    def test_zero_yield_symbols_preserved_and_flagged(self):
        series = _bdate_series("2027-01-05", 25, [101] * 25)
        for sym in ("EA", "JNJ", "ED"):
            entry = _entry(symbol=sym, dividend_yield_pct=0.0, price=100.0)
            row = evaluate_signal(entry, series, None, None, False, date(2027, 3, 1))
            self.assertEqual(row["dividend_yield_pct"], 0.0)
            self.assertIn("SOURCE_DATA_QUALITY_WARNING", row["source_quality_flags"])
            self.assertEqual(row["evaluation_status"], "OK")


class ItwSingleRecordTests(unittest.TestCase):
    def test_itw_evaluated_only_from_delivered_record(self):
        # The Sep 10 QUALIFIED_BUT_DELIVERY_FAILED occurrence was never written
        # to history.json; only the Sep 15 delivered occurrence exists here.
        history = {
            "itw_sep15_key": _entry(symbol="ITW", alerted_at="2026-09-14T14:18:04.706713+00:00", price=268.16),
        }
        series = _bdate_series("2026-09-14", 25, [270.0] * 25)
        price_data = {"ITW": series}
        rows = evaluate_history(history, price_data, {}, date(2026, 12, 1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["symbol"], "ITW")
        self.assertEqual(rows[0]["alerted_at_utc"], "2026-09-14T14:18:04.706713+00:00")
        self.assertEqual(rows[0]["evaluation_status"], "OK")


class HistoryImmutabilityTests(unittest.TestCase):
    def test_history_dict_never_mutated(self):
        history = {
            "a": _entry(symbol="TGT"),
            "b": _entry(symbol="TRV", alerted_at="2027-01-05T14:00:00+00:00"),
        }
        frozen = copy.deepcopy(history)
        series = _bdate_series("2027-01-04", 25, [101] * 25)
        price_data = {"TGT": series, "TRV": series}
        evaluate_history(history, price_data, {}, date(2027, 3, 1))
        self.assertEqual(history, frozen)


class OrderingTests(unittest.TestCase):
    def test_output_ordering_deterministic_regardless_of_insertion_order(self):
        series = _bdate_series("2027-01-04", 25, [101] * 25)
        price_data = {"AAA": series, "ZZZ": series}
        history_a = {
            "k1": _entry(symbol="ZZZ", alerted_at="2027-01-04T10:00:00+00:00"),
            "k2": _entry(symbol="AAA", alerted_at="2027-01-04T10:00:00+00:00"),
        }
        history_b = {
            "k2": _entry(symbol="AAA", alerted_at="2027-01-04T10:00:00+00:00"),
            "k1": _entry(symbol="ZZZ", alerted_at="2027-01-04T10:00:00+00:00"),
        }
        rows_a = evaluate_history(history_a, price_data, {}, date(2027, 3, 1))
        rows_b = evaluate_history(history_b, price_data, {}, date(2027, 3, 1))
        self.assertEqual([r["symbol"] for r in rows_a], ["AAA", "ZZZ"])
        self.assertEqual([r["symbol"] for r in rows_a], [r["symbol"] for r in rows_b])


class SummaryMaturityTests(unittest.TestCase):
    def test_pending_t20_excluded_from_mature_denominator(self):
        base_row = {
            "plus_3_status": "OK", "plus_5_status": "OK",
            "trading_days_to_plus_3": 2, "trading_days_to_plus_5": 4,
            "max_drawdown_pct_t20": -1.0, "t20_return_pct": 5.0,
            "dividend_adjusted_t20_return_pct": 5.5, "spy_t20_return_pct": 1.0,
            "excess_t20_return_pct": 4.0, "evaluation_status": "OK",
            "source_quality_flags": "", "symbol": "AAA",
        }
        rows = [
            {**base_row, "symbol": "AAA", "_t20_status": "OK"},
            {**base_row, "symbol": "BBB", "_t20_status": "OK"},
            {
                **base_row, "symbol": "CCC", "_t20_status": "PENDING",
                "t20_return_pct": None, "dividend_adjusted_t20_return_pct": None,
                "spy_t20_return_pct": None, "excess_t20_return_pct": None,
                "max_drawdown_pct_t20": None, "plus_3_status": "PENDING",
                "plus_5_status": "PENDING", "trading_days_to_plus_3": None,
                "trading_days_to_plus_5": None, "evaluation_status": "PENDING",
            },
        ]
        summary = build_summary(rows)
        self.assertEqual(summary["mature_t20_count"], 2)
        self.assertEqual(summary["pending_t20_count"], 1)
        self.assertEqual(summary["symbols_pending"], ["CCC"])


class RunReadOnlyTests(unittest.TestCase):
    def test_run_writes_outputs_without_touching_history_file(self, ):
        import json
        import tempfile
        from pathlib import Path

        history = {"a": _entry(symbol="TGT")}
        with tempfile.TemporaryDirectory() as tmp:
            history_path = Path(tmp) / "history.json"
            history_path.write_text(json.dumps(history), encoding="utf-8")
            before = history_path.read_text(encoding="utf-8")

            series = _bdate_series("2027-01-05", 25, [110] * 25)
            out_dir = Path(tmp) / "out"
            rows, summary, csv_path, summary_path = run(
                history_path, out_dir=out_dir, as_of=date(2027, 3, 1),
                price_data={"TGT": series}, dividends_data={},
            )
            self.assertEqual(history_path.read_text(encoding="utf-8"), before)
            self.assertTrue(csv_path.exists())
            self.assertTrue(summary_path.exists())
            self.assertEqual(summary["total_delivered_signals"], 1)


if __name__ == "__main__":
    unittest.main()
