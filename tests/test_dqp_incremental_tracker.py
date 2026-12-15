"""Offline P1 integration contracts; all prices are fixtures."""
import copy
import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from tools import dqp_performance_evaluator as evaluator
from tools import dqp_incremental_tracker as tracker


def entry(symbol, day="2026-02-02", price=100.0):
    return {"symbol": symbol, "alerted_at": day + "T15:00:00+00:00",
            "ex_date": "2026-02-20", "price": price, "dividend_yield_pct": 2.0}


def row(e, status):
    r = dict.fromkeys(evaluator.CSV_FIELDS, "")
    r.update(symbol=e["symbol"], alerted_at_utc=e["alerted_at"],
             ex_date=e["ex_date"], signal_price=str(e["price"]),
             evaluation_status=status)
    return r


def fixture():
    old = {"done": entry("OLD", "2025-11-03"),
           "excluded": entry("BAD", "2025-11-04"),
           "active": entry("AAA")}
    current = dict(old, new=entry("BBB", "2026-02-03"))
    rows = [row(old["done"], "OK"), row(old["excluded"], "ERROR"),
            row(old["active"], "PENDING")]
    rows[0].update(t20_return_pct="4.0", t20_date="2025-12-01",
                   dividend_adjusted_t20_return_pct="4.5")
    rows[1]["notes"] = "alert_price_outside_observed_range"
    return old, current, rows


def bars():
    # Synthetic session calendar, not a live NYSE calendar.
    sessions = pd.bdate_range("2026-02-02", periods=21)
    f = pd.DataFrame(index=sessions)
    for symbol in ("AAA", "BBB", "SPY"):
        closes = [100.0] + [104.0] + [106.0] * 19
        if symbol == "SPY":
            closes = [100.0] * 21
        for field, values in (
            ("Close", closes), ("Low", [99.0] * 21),
            ("High", [107.0] * 21), ("Dividends", [0.0] * 21),
            ("Stock Splits", [0.0] * 21),
        ):
            f[(field, symbol)] = values
    f.columns = pd.MultiIndex.from_tuples(f.columns)
    return f, [str(d.date()) for d in sessions]


class TrackerTests(unittest.TestCase):
    def seed(self):
        old, current, rows = fixture()
        return tracker.seed_state(old, current, rows, "2026-02-02", {"fixture": "seed"})

    def test_seed_preserves_accepted_results_and_requests_only_active(self):
        s = self.seed()
        self.assertEqual({k:v["status"] for k,v in s["records"].items()},
                         {"done":"FROZEN","excluded":"EXCLUDED","active":"ACTIVE","new":"ACTIVE"})
        self.assertEqual(s["records"]["done"]["result"], fixture()[2][0])
        self.assertEqual(s["records"]["excluded"]["result"], fixture()[2][1])
        self.assertEqual(tracker.plan(s, "2026-02-03")["symbols"], ["AAA","BBB","SPY"])
        self.assertEqual(tracker.plan(s, "2026-02-02")["symbols"], ["AAA","SPY"])

    def test_changed_or_removed_history_is_rejected(self):
        old, cur, rows = fixture()
        cur = copy.deepcopy(cur)
        cur["done"]["price"] = 101.0
        with self.assertRaises(ValueError):
            tracker.seed_state(old, cur, rows, "2026-02-02", {})
        del cur["done"]
        with self.assertRaises(ValueError):
            tracker.seed_state(old, cur, rows, "2026-02-02", {})
        s = self.seed()
        current = fixture()[1]
        del current["active"]
        with self.assertRaises(ValueError):
            tracker.reconcile(s, current)

    def test_new_signals_append_without_mutating_previous_state(self):
        s = self.seed()
        current = fixture()[1]
        current["next"] = entry("CCC","2026-02-04")
        out = tracker.reconcile(s, current)
        self.assertNotIn("next", s["records"])
        self.assertEqual(out["records"]["next"]["status"],"ACTIVE")
        self.assertEqual(out["records"]["done"],s["records"]["done"])

    def test_targets_and_completion_use_existing_evaluator_and_deduplicate(self):
        s = self.seed()
        frame, sessions = bars()
        with patch.object(evaluator.yf, "download", side_effect=AssertionError("network forbidden")), \
             patch.object(evaluator, "evaluate_signal", wraps=evaluator.evaluate_signal) as evaluate:
            updated = tracker.advance(s, frame, sessions, sessions[2], {"bars":"fixture"})
            self.assertEqual(evaluate.call_count, 2)
            # Both symbols use the same price path, but BBB was alerted one
            # session later. Its frozen entry is still 100, not its anchor close.
            # BBB reaches both thresholds on its first post-alert session.
            self.assertEqual(set(updated["events"]), {
                "active:plus_3", "active:plus_5", "new:plus_3", "new:plus_5"})
            expected = {
                "active:plus_3": (sessions[1], 1),
                "active:plus_5": (sessions[2], 2),
                "new:plus_3": (sessions[2], 1),
                "new:plus_5": (sessions[2], 1),
            }
            for key, (session, trading_days) in expected.items():
                with self.subTest(event=key):
                    event = updated["events"][key]
                    self.assertEqual(event["session"], session)
                    self.assertEqual(event["trading_days"], trading_days)
                    self.assertEqual(event["disposition"], "READY")
            self.assertEqual(updated["records"]["done"],s["records"]["done"])
            self.assertEqual(updated["records"]["active"]["progress"]["latest_return_pct"],6.0)
            self.assertEqual(updated["records"]["new"]["progress"]["latest_return_pct"],6.0)
            again = tracker.advance(updated, frame, sessions, sessions[2], {"bars":"fixture"})
            self.assertEqual(again,updated)
            closed = tracker.advance(again, frame, sessions, sessions[-1], {"bars":"fixture"})
            self.assertEqual(closed["records"]["active"]["status"],"FROZEN")
            self.assertIn("active:t20",closed["events"])
            self.assertEqual(closed["records"]["new"]["status"],"ACTIVE")
            self.assertEqual(tracker.plan(closed,sessions[-1])["symbols"],["BBB","SPY"])
        self.assertEqual(s["events"],{})

    def test_baseline_target_is_not_queued_again(self):
        old,current,rows = fixture()
        rows[-1].update(plus_3_status="OK",first_plus_3_date="2026-02-03",
                        trading_days_to_plus_3="1")
        s = tracker.seed_state(old,current,rows,"2026-02-03",{})
        frame,sessions=bars()
        out=tracker.advance(s,frame,sessions,sessions[2],{})
        self.assertEqual(out["events"]["active:plus_3"]["disposition"],"BASELINE")
        self.assertEqual(out["events"]["active:plus_5"]["disposition"],"READY")

    def test_missing_bar_or_action_data_does_not_finalize(self):
        s=self.seed(); frame,sessions=bars()
        frame.loc[frame.index[5],("Close","AAA")]=float("nan")
        out=tracker.advance(s,frame,sessions,sessions[-1],{})
        self.assertEqual(out["records"]["active"]["status"],"ACTIVE")
        self.assertNotIn("active:t20",out["events"])
        frame,sessions=bars()
        frame.loc[frame.index[5],("Dividends","AAA")]=float("nan")
        out=tracker.advance(s,frame,sessions,sessions[-1],{})
        self.assertEqual(out["records"]["active"]["status"],"ACTIVE")
        self.assertNotIn("active:t20",out["events"])

    def test_no_calendar_regression_or_non_session_cutoff(self):
        s=self.seed(); frame,sessions=bars()
        for cutoff,calendar in (("2026-02-01",sessions),
                                ("2026-02-07",sessions),
                                (sessions[2],list(reversed(sessions)))):
            with self.assertRaises(ValueError):
                tracker.advance(s,frame,calendar,cutoff,{})

    def test_immutable_output_rejects_different_content(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"state.json"
            self.assertEqual(tracker.publish(p,{"a":1}),"CREATED")
            self.assertEqual(tracker.publish(p,{"a":1}),"UNCHANGED")
            with self.assertRaises(FileExistsError):
                tracker.publish(p,{"a":2})
            self.assertEqual(p.read_text(),'{\n  "a": 1\n}\n')


if __name__=="__main__":
    unittest.main()
