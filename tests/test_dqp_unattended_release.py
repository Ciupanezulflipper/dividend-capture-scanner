"""Release boundary checks for P1 controller; no live I/O."""
import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import pandas as pd

from tools import dqp_unattended_controller as c
from tools import dqp_incremental_tracker as tracker
from test_dqp_incremental_tracker import fixture, bars


class ReleaseBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "p1"
        old, self.history, rows = fixture()
        self.seed = tracker.seed_state(old, self.history, rows, "2026-02-02", {})
        self.frame, self.sessions = bars()
        self.calls = []

    def fetch(self, symbols, start, end):
        self.calls.append((symbols, start, end))
        return self.frame.loc[start:end, self.frame.columns.get_level_values(1).isin(symbols)]

    def cycle(self, **kw):
        args = dict(root=self.root, history=self.history, seed_state=self.seed,
                    seed_bars=self.frame.iloc[:2], sessions=self.sessions,
                    cutoff=self.sessions[2], fetch=self.fetch)
        args.update(kw)
        return c.run_cycle(**args)

    def test_calendar_requires_prior_completed_session_and_verified_horizon(self):
        cal = {"sessions":["2026-12-10","2026-12-11","2026-12-14"],
               "valid_through":"2026-12-20","source":"verified fixture"}
        self.assertEqual(c.completed_session(cal,date(2026,12,14)),("2026-12-11","2026-W50"))
        with self.assertRaises(ValueError):
            c.completed_session(cal,date(2026,12,14),"2026-12-14")
        with self.assertRaises(ValueError):
            c.completed_session(cal,date(2026,12,21))
        bad=dict(cal,sessions=["2026-12-14","2026-12-10","2026-12-11"])
        with self.assertRaises(ValueError):
            c.completed_session(bad,date(2026,12,14))

    def test_history_mismatch_and_recovery_marker_block(self):
        p = Path(self.tmp.name) / "history.json"
        backup = p.with_name("history.json.last-good")
        p.write_text(json.dumps(self.history))
        backup.write_text("{}")
        with self.assertRaises(ValueError):
            c.stable_history(p)
        backup.write_bytes(p.read_bytes())
        self.assertEqual(c.stable_history(p), self.history)
        p.with_name("history.json.recovery-required").touch()
        with self.assertRaises(ValueError):
            c.stable_history(p)

    def test_tampered_state_stops_before_new_request(self):
        self.cycle()
        (self.root/"runs"/self.sessions[2]/"state.json").write_text("{}")
        with self.assertRaises(ValueError):
            self.cycle(cutoff=self.sessions[3])
        self.assertEqual(len(self.calls),1)

    def test_network_disabled_does_not_consume_request_intent(self):
        with self.assertRaises(RuntimeError):
            self.cycle(fetch=None)
        self.assertFalse((self.root/"runs"/self.sessions[2]/"request.json").exists())
        self.cycle()
        self.assertEqual(len(self.calls),1)

    def test_future_or_unrequested_provider_bar_is_rejected(self):
        def future(symbols,start,end):
            f=self.fetch(symbols,start,end)
            later=self.frame.loc[[self.sessions[3]], f.columns]
            return pd.concat([f,later])
        with self.assertRaises(ValueError):
            self.cycle(fetch=future)
        self.assertFalse((self.root/"runs"/self.sessions[2]/"evaluation.json").exists())

    def test_saved_interrupted_batch_must_be_resumed_before_later_request(self):
        with patch.object(tracker,"advance",side_effect=RuntimeError("simulated interruption")):
            with self.assertRaises(RuntimeError):
                self.cycle()
        self.assertTrue((self.root/"runs"/self.sessions[2]/"batch.json").exists())
        with self.assertRaises(RuntimeError):
            self.cycle(cutoff=self.sessions[3])
        self.assertEqual(len(self.calls),1)
        self.cycle()
        self.assertEqual(len(self.calls),1)

    def test_benchmark_split_cannot_finalize_a_false_return(self):
        cache=self.frame.copy()
        cache.loc[cache.index[2],("Stock Splits","SPY")]=2.0
        with self.assertRaises(ValueError):
            self.cycle(seed_bars=cache,cutoff=self.sessions[-1])
        self.assertEqual(self.calls,[])

    def test_weekly_report_discloses_degraded_data(self):
        messages=[]
        def partial(symbols,start,end):
            f=self.fetch(symbols,start,end).copy()
            f.loc[:,("Dividends","AAA")]=float("nan")
            return f
        from types import SimpleNamespace
        def send(kind,subject,message):
            messages.append((kind,message))
            return SimpleNamespace(attempted=True,delivered=True,outcome="delivered",status_code=200)
        result=self.cycle(fetch=partial,send=send,weekly_key="2026-W06")
        self.assertEqual(result["status"],"DEGRADED")
        self.assertIn("DEGRADED",dict(messages)["performance_weekly"])


if __name__=="__main__":
    unittest.main()
