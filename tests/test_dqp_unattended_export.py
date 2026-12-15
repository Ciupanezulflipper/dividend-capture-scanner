"""Private archive handoff contracts, with fixture-only data."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from tools import dqp_unattended_controller as c
from tools import dqp_incremental_tracker as tracker
from test_dqp_incremental_tracker import fixture, bars


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "p1"
        old, self.history, rows = fixture()
        self.seed = tracker.seed_state(old, self.history, rows, "2026-02-02", {})
        self.frame, self.sessions = bars()
        self.cutoff = self.sessions[2]

    def cycle(self, send):
        return c.run_cycle(root=self.root, history=self.history, seed_state=self.seed,
                           seed_bars=self.frame, sessions=self.sessions, cutoff=self.cutoff,
                           fetch=None, send=send)

    def verify_bundle(self, result, status):
        base = self.root / "export-ready"
        manifest = base / result["export_manifest"]
        data = manifest.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), manifest.stem)
        doc = json.loads(data)
        self.assertEqual(doc["as_of"],self.cutoff)
        self.assertEqual(doc["delivery_status"],status)
        self.assertEqual(set(doc["artifacts"]),{"evaluation.json","state.json","delivery.json"})
        for name, info in doc["artifacts"].items():
            file = base / info["path"]
            self.assertEqual(file.name,name)
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),info["sha256"])
        self.assertEqual(list(base.rglob("*.csv*")),[])
        return result["export_manifest"]

    def test_export_is_content_addressed_and_replay_stable(self):
        def send(kind,subject,message):
            return SimpleNamespace(attempted=True,delivered=True,outcome="delivered",status_code=200)
        result=self.cycle(send)
        self.verify_bundle(result,"DELIVERED")
        self.assertEqual(self.cycle(send),result)

    def test_delivery_uncertainty_is_exported_without_secret_details(self):
        def send(kind,subject,message):
            raise TimeoutError("PRIVATE_CREDENTIAL_PLACEHOLDER")
        result=self.cycle(send)
        self.verify_bundle(result,"UNCONFIRMED")
        for path in (self.root/"export-ready").rglob("*.json"):
            self.assertNotIn("PRIVATE_CREDENTIAL_PLACEHOLDER",path.read_text())
        self.assertEqual(self.cycle(send),result)


if __name__=="__main__":
    unittest.main()
