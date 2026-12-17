"""Offline P1 shadow integration; synthetic data only."""
import gzip
import hashlib
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools import dqp_unattended_controller as c
from tools import dqp_incremental_tracker as tracker
from test_dqp_incremental_tracker import fixture, bars


def canonical_history(history):
    out = {}
    for entry in history.values():
        e = dict(entry, ma=95.0, rsi=36.0, days_away=12)
        key = hashlib.sha1(f'{e["symbol"]}:{e["ex_date"]}'.encode()).hexdigest()[:12]
        out[key] = e
    return out


class ShadowIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.assertIn("shadow_reporting", inspect.signature(c.run_cycle).parameters,
                      "Shadow reporting integration is missing")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "p1"
        old, cur, rows = fixture()
        self.history = canonical_history(cur)
        self.seed = tracker.seed_state(canonical_history(old), self.history, rows, "2026-02-02", {})
        self.frame, self.sessions = bars()
        self.cutoff = self.sessions[2]
        self.sends = []

    def send(self, kind, subject, message):
        self.sends.append((kind, message))
        return SimpleNamespace(attempted=True, delivered=True, outcome="delivered", status_code=200)

    def cycle(self, **kw):
        args = dict(root=self.root, history=self.history, seed_state=self.seed,
                    seed_bars=self.frame.iloc[:3], sessions=self.sessions,
                    cutoff=self.cutoff, fetch=None, send=self.send, weekly_key="2026-W06",
                    shadow_reporting=True)
        args.update(kw)
        return c.run_cycle(**args)

    def test_existing_schedule_disabled_by_default(self):
        self.assertFalse(inspect.signature(c.run_cycle).parameters["shadow_reporting"].default)
        result = self.cycle(shadow_reporting=False)
        self.assertNotIn("shadow_status", result)
        self.assertFalse((self.root/"shadow-reports").exists())
        self.assertNotIn("SHADOW v1", self.sends[-1][1])

    def test_private_report_and_same_existing_messages_are_idempotent(self):
        result = self.cycle()
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["shadow_status"], "COMPLETE")
        self.assertEqual([x[0] for x in self.sends], ["performance_milestones","performance_weekly"])
        self.assertIn("opp 95/100; price risk UNKNOWN", self.sends[0][1])
        self.assertIn("SHADOW v1 | prospective only", self.sends[-1][1])
        self.assertIn("Cumulative: all", self.sends[-1][1])
        self.assertIn("All: 0 records, 0 mature", self.sends[-1][1])
        path = self.root / result["shadow_report"]
        raw = path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest()+".json.gz", path.name)
        report = json.loads(gzip.decompress(raw))
        self.assertEqual(report["state_sha256"], result["state_sha256"])
        self.assertEqual(report["cache_sha256"], result["cache_sha256"])
        self.assertEqual(len(report["signals"]), 4)
        self.assertEqual(report["opportunity_cohorts"]["PROSPECTIVE"]["all"]["records"], 0)
        self.assertEqual(report["opportunity_cohorts"]["HISTORICAL"]["all"]["records"], 4)
        manifest = json.loads((self.root/"export-ready"/result["export_manifest"]).read_bytes())
        self.assertEqual(set(manifest["artifacts"]), {"evaluation.json","state.json","delivery.json"})
        self.assertEqual(self.cycle(), result)
        self.assertEqual(len(self.sends), 2)
        self.assertEqual(len(list((self.root/"shadow-reports").rglob("*.gz"))), 1)

    def test_shadow_exception_does_not_prevent_core_delivery_or_export(self):
        with patch("tools.dqp_shadow_reporting.build_report", side_effect=ValueError("private placeholder")):
            result = self.cycle()
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["delivery_status"], "DELIVERED")
        self.assertEqual(result["shadow_status"], "UNAVAILABLE")
        self.assertEqual(result["shadow_error"], "ValueError")
        self.assertNotIn("private placeholder", str(result))
        self.assertEqual(len(self.sends), 2)
        self.assertIn("Shadow report unavailable", self.sends[-1][1])
        self.assertTrue((self.root/"export-ready"/result["export_manifest"]).exists())

    def test_offline_gate_no_telegram_and_no_network(self):
        result = self.cycle(send=None)
        self.assertEqual(result["shadow_status"], "COMPLETE")
        self.assertEqual(result["delivery_status"], "DISABLED")
        self.assertEqual(self.sends, [])
        self.assertFalse(list((self.root/"notifications").glob("*.intent.json")))

    def test_future_alert_is_not_scored_and_registration_is_fixed(self):
        from tools import dqp_shadow_reporting as s
        current = self.cycle(send=None)
        state = json.loads((self.root/"runs"/self.cutoff/"state.json").read_bytes())
        future = dict(next(iter(state["records"].values()))["entry"],
                      symbol="FUT", alerted_at="2027-01-04T15:00:00+00:00")
        key = hashlib.sha1(f'FUT:{future["ex_date"]}'.encode()).hexdigest()[:12]
        state["records"][key] = {"entry":future, "status":"ACTIVE", "result":None}
        report = s.build_report(state, self.frame.iloc[:3], self.sessions, current)
        self.assertEqual(report["excluded_future_alerts"], 1)
        self.assertNotIn(key, report["signals"])
        self.assertEqual(report["opportunity_registered_at"], "2026-12-15T17:38:14Z")
        self.assertEqual(report["research_registered_at"], "2026-12-15T17:49:39Z")

    def test_prospective_weekly_scores_and_risk_unknown(self):
        import pandas as pd
        from tools import dqp_shadow_reporting as s
        dates = ["2026-12-16", "2026-12-17", "2026-12-18"]
        frame = self.frame.iloc[:3].copy()
        frame.index = pd.to_datetime(dates)
        records = {}
        for symbol, days, ma, rsi in (("AAA",12,95.0,36.0),("BBB",20,98.0,31.0)):
            e = {"symbol":symbol, "price":100.0,"ma":ma,"rsi":rsi,
                 "days_away":days,"dividend_yield_pct":2.5,
                 "alerted_at":"2026-12-16T15:00:00+00:00","ex_date":"2027-01-05"}
            key = hashlib.sha1(f'{symbol}:{e["ex_date"]}'.encode()).hexdigest()[:12]
            records[key] = {"entry":e,"status":"ACTIVE","result":None}
        state = {"as_of":dates[-1],"records":records}
        result = {"as_of":dates[-1],"status":"COMPLETE","state_sha256":"a"*64,
                  "cache_sha256":"b"*64,"provenance":{"calendar_sha256":"c"*64}}
        report = s.build_report(state, frame, dates, result)
        self.assertEqual(report["opportunity_cohorts"]["PROSPECTIVE"]["all"]["records"],2)
        self.assertEqual(report["risk_cohorts"]["PROSPECTIVE"]["UNKNOWN"]["records"],2)
        msg = s.weekly_text(report,"2026-W51")
        self.assertIn("AAA: opportunity 95/100 (PRIORITIZE), price risk UNKNOWN",msg)
        self.assertIn("BBB: opportunity 30/100 (DEPRIORITIZE), price risk UNKNOWN",msg)
        self.assertIn("All: 2 records, 0 mature; median net UNKNOWN%",msg)
        self.assertLess(len(msg),3000)


if __name__ == "__main__":
    unittest.main()
