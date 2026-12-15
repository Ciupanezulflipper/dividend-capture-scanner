"""Offline contracts for the unattended DQP P1 controller."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import pandas as pd
from tools import dqp_incremental_tracker as tracker
from tools import dqp_performance_evaluator as ev
from test_dqp_incremental_tracker import fixture, bars

controller = None
if importlib.util.find_spec("tools.dqp_unattended_controller"):
    from tools import dqp_unattended_controller as controller


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(controller, "Unattended controller is not implemented")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "private"
        old, self.history, rows = fixture()
        self.seed = tracker.seed_state(old, self.history, rows, "2026-02-02", {})
        self.frame, self.sessions = bars()
        self.cutoff = self.sessions[2]
        self.cache = self.frame.iloc[:2].copy()
        self.calls = []
        self.sends = []

    def fetch(self, symbols, start, end):
        self.calls.append((symbols, start, end))
        return self.frame.loc[start:end, self.frame.columns.get_level_values(1).isin(symbols)]

    def send(self, kind, subject, message):
        self.sends.append((kind, subject, message))
        return SimpleNamespace(attempted=True, delivered=True, outcome="delivered", status_code=200)

    def cycle(self, **kw):
        args = dict(root=self.root, history=self.history, seed_state=self.seed,
                    seed_bars=self.cache, sessions=self.sessions, cutoff=self.cutoff,
                    fetch=self.fetch, send=self.send, weekly_key=None)
        args.update(kw)
        return controller.run_cycle(**args)

    def test_only_missing_sessions_and_replay_no_duplicate_requests_or_alerts(self):
        result = self.cycle()
        self.assertEqual(self.calls, [(["AAA","BBB","SPY"], self.cutoff, self.cutoff)])
        self.assertEqual(result["summary"]["records"], 4)
        self.assertEqual(result["missing_after"], [])
        self.assertEqual(len(self.sends), 1)
        self.assertIn("AAA", self.sends[0][2])
        self.assertEqual(self.cycle(), result)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.sends), 1)
        state = json.loads((self.root/"runs"/self.cutoff/"state.json").read_text())
        self.assertEqual(state["records"]["done"],self.seed["records"]["done"])
        self.assertEqual(state["records"]["excluded"],self.seed["records"]["excluded"])

    def test_no_fetch_when_cache_covers_window_and_weekly_once(self):
        result = self.cycle(seed_bars=self.frame, weekly_key="2026-W06")
        self.assertEqual(self.calls, [])
        self.assertEqual(result["missing_after"],[])
        self.assertEqual([x[0] for x in self.sends],["performance_milestones","performance_weekly"])
        self.cycle(seed_bars=self.frame, weekly_key="2026-W06")
        self.assertEqual(len(self.sends),2)

    def test_partial_data_stays_unknown_and_no_same_cutoff_retry(self):
        def partial(symbols,start,end):
            f=self.fetch(symbols,start,end)
            f.loc[:,("Dividends","AAA")]=float("nan")
            return f
        result=self.cycle(fetch=partial,send=None)
        self.assertTrue(result["missing_after"])
        self.assertEqual(result["status"],"DEGRADED")
        self.cycle(fetch=partial,send=None)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.sends,[])

    def test_transport_failure_is_not_retried_on_replay_or_next_cutoff(self):
        def broken(kind,subject,message):
            self.sends.append((kind,subject,message))
            raise TimeoutError("ambiguous response")
        first=self.cycle(send=broken)
        self.assertEqual(first["delivery_status"],"UNCONFIRMED")
        self.cycle(send=broken)
        self.assertEqual(len(self.sends),1)
        self.cycle(cutoff=self.sessions[3],send=broken)
        self.assertEqual(len(self.sends),1)

    def test_failed_fetch_does_not_repeat_same_cutoff(self):
        def broken(symbols,start,end):
            self.calls.append((symbols,start,end))
            raise TimeoutError("failed")
        with self.assertRaises(RuntimeError):
            self.cycle(fetch=broken)
        with self.assertRaises(RuntimeError):
            self.cycle(fetch=self.fetch)
        self.assertEqual(len(self.calls),1)

    def test_conflicting_cached_observation_fails_closed(self):
        cache=self.cache.copy()
        cache.loc[cache.index[1],("Dividends","AAA")]=float("nan")
        def changed(symbols,start,end):
            f=self.fetch(symbols,start,end).copy()
            f.loc[f.index[0],("Close","AAA")]=999.0
            return f
        with self.assertRaises(ValueError):
            self.cycle(seed_bars=cache,fetch=changed)
        self.assertFalse((self.root/"runs"/self.cutoff/"evaluation.json").exists())
        self.assertEqual(self.sends,[])

    def test_frozen_results_and_seed_ready_events_not_resent(self):
        old=tracker.advance(self.seed,self.frame,self.sessions,self.cutoff,{})
        result=self.cycle(seed_state=old,seed_bars=self.frame,cutoff=self.sessions[3])
        self.assertEqual(self.calls,[])
        self.assertEqual(self.sends,[])
        self.assertEqual(result["summary"]["records"],4)

    def test_concurrent_run_lock_stops_without_request(self):
        self.root.mkdir()
        (self.root/"cycle.lock").write_text("held")
        with self.assertRaises(RuntimeError):
            self.cycle()
        self.assertEqual(self.calls,[])


if __name__=="__main__":
    unittest.main()
