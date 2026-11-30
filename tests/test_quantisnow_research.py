import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from tools.quantisnow_research import Evidence, Ledger, Quota, Signal, investigate

UTC = timezone.utc


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'research.sqlite3'
        self.now = datetime(2026, 11, 30, 12, tzinfo=UTC)
        self.quota = Quota('2026-11', 95, 5)
        self.ledger = Ledger.initialize(self.path, self.clock, self.quota)
        self.ledger.set_enabled(True)
        self.calls = []

    def clock(self):
        return self.now

    def signal(self, n=0):
        return Signal(f'T{n}', str(200406 + n), datetime(2026, 11, 30, 10, tzinfo=UTC))

    def evidence(self, signal, **overrides):
        values = dict(cik=signal.cik, accession='0000200406-26-000197',
                      accepted_at=datetime(2026, 10, 21, 20, tzinfo=UTC),
                      url=f'https://www.sec.gov/Archives/edgar/data/{int(signal.cik)}/000020040626000197/0000200406-26-000197-index.htm',
                      risk='MEDIUM', finding='Material event verified by SEC adapter')
        values.update(overrides)
        return Evidence(**values)

    def vendor(self, signal, purpose):
        self.calls.append((signal.symbol, purpose))
        return 'untrusted discovery hint'

    def test_sec_first_uses_no_vendor(self):
        s = self.signal()
        result = investigate(self.ledger, s, lambda *_: self.evidence(s), self.vendor, self.quota)
        self.assertEqual((result.status, result.attempts), ('VERIFIED', 0))
        self.assertEqual(self.calls, [])

    def test_discovery_then_sec_verification(self):
        s = self.signal()
        result = investigate(self.ledger, s, lambda _, hints: self.evidence(s) if hints else None,
                             self.vendor, self.quota, follow_up=True)
        self.assertEqual((result.status, result.attempts), ('VERIFIED', 1))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result.evidence.risk, 'MEDIUM')

    def test_duplicate_across_restart(self):
        s = self.signal()
        investigate(self.ledger, s, lambda *_: None, self.vendor, self.quota)
        restarted = Ledger(self.path, self.clock)
        result = investigate(restarted, s, lambda *_: self.fail('duplicate SEC call'), self.vendor, self.quota)
        self.assertEqual(result.status, 'DUPLICATE')
        self.assertEqual(len(self.calls), 1)

    def test_two_call_ceiling_and_unverified_vendor_hints(self):
        s = self.signal()
        result = investigate(self.ledger, s, lambda *_: None, self.vendor, self.quota, follow_up=True)
        self.assertEqual((result.status, result.attempts, result.evidence), ('UNKNOWN', 2, None))
        self.assertEqual(len(self.calls), 2)
        self.now = datetime(2026, 12, 1, tzinfo=UTC)
        self.assertIsNone(self.ledger.reserve(s, Quota('2026-12', 93, 0), 'follow_up'))

    def test_five_pilot_calls_count_concurrent_month_cap(self):
        def job(n):
            return investigate(Ledger(self.path, self.clock), self.signal(n), lambda *_: None,
                               self.vendor, self.quota).attempts
        with ThreadPoolExecutor(max_workers=8) as pool:
            counts = list(pool.map(job, range(12)))
        self.assertEqual(sum(counts), 5)
        self.assertEqual(len(self.calls), 5)

    def test_month_rollover_bucharest_and_nonrenewing_free_quota(self):
        self.now = datetime(2026, 11, 30, 21, 59, tzinfo=UTC)
        s = self.signal(1)
        self.assertEqual(self.ledger.claim(s), 'CLAIMED')
        self.assertIsNotNone(self.ledger.reserve(s, Quota('2026-11', 1, 9), 'material_events'))
        self.now = datetime(2026, 11, 30, 22, tzinfo=UTC)
        s2 = self.signal(2)
        self.assertEqual(self.ledger.claim(s2), 'CLAIMED')
        self.assertIsNone(self.ledger.reserve(s2, Quota('2026-11', 1, 9), 'material_events'))
        self.assertIsNone(self.ledger.reserve(s2, Quota('2026-12', 100, 0), 'material_events'))

    def test_month_rollover_resets_monthly_limit_only(self):
        s = self.signal(1)
        self.ledger.claim(s)
        self.assertIsNotNone(self.ledger.reserve(s, Quota('2026-11', 95, 9), 'material_events'))
        self.now = datetime(2026, 11, 30, 22, tzinfo=UTC)
        s2 = self.signal(2)
        self.ledger.claim(s2)
        self.assertIsNotNone(self.ledger.reserve(s2, Quota('2026-12', 94, 0), 'material_events'))

    def test_missing_quota_uses_sec_only_and_unknown(self):
        result = investigate(self.ledger, self.signal(), lambda *_: None, self.vendor)
        self.assertEqual((result.status, result.attempts), ('UNKNOWN', 0))
        self.assertEqual(self.calls, [])

    def test_missing_ledger_does_not_recreate_or_call_vendor(self):
        missing = Path(self.temp.name) / 'missing.sqlite3'
        result = investigate(Ledger(missing, self.clock), self.signal(), lambda *_: None, self.vendor, self.quota)
        self.assertEqual(result.status, 'LEDGER_UNAVAILABLE')
        self.assertFalse(missing.exists())
        self.assertEqual(self.calls, [])

    def test_disabled_no_calls(self):
        self.ledger.set_enabled(False)
        result = investigate(self.ledger, self.signal(), lambda *_: self.fail('disabled SEC call'), self.vendor, self.quota)
        self.assertEqual((result.status, result.attempts), ('DISABLED', 0))
        self.assertEqual(self.calls, [])

    def test_failure_charged_no_retry_and_no_exception_details_stored(self):
        def broken(s, p):
            self.vendor(s, p)
            raise RuntimeError('private token must not be stored')
        result = investigate(self.ledger, self.signal(), lambda *_: None, broken, self.quota, follow_up=True)
        self.assertEqual((result.status, result.attempts), ('UNKNOWN', 1))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('select outcome from attempts').fetchall(), [('error',)])
        self.assertEqual(len(self.calls), 1)

    def test_crash_reservation_remains_charged(self):
        s = self.signal(1)
        self.ledger.claim(s)
        self.assertIsNotNone(self.ledger.reserve(s, Quota('2026-11', 1, 5), 'material_events'))
        restarted = Ledger(self.path, self.clock)
        result = investigate(restarted, self.signal(2), lambda *_: None, self.vendor, self.quota)
        self.assertEqual(result.attempts, 0)
        self.assertEqual(self.calls, [])

    def test_future_filing_and_wrong_issuer_never_clear(self):
        for n, values in enumerate(({'accepted_at': datetime(2026, 12, 1, tzinfo=UTC)}, {'cik': '123'}, {'url': 'https://example.com/fake'}, {'risk': 'UNKNOWN'})):
            s = self.signal(n)
            result = investigate(self.ledger, s, lambda *_: self.evidence(s, **values), self.vendor, None)
            self.assertEqual(result.status, 'UNKNOWN')
            self.assertIsNone(result.evidence)

    def test_simultaneous_duplicate_is_investigated_once(self):
        s = self.signal()
        def job(_):
            return investigate(Ledger(self.path, self.clock), s, lambda *_: None,
                               self.vendor, self.quota)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(job, range(8)))
        self.assertEqual(sum(r.attempts for r in results), 1)
        self.assertEqual(sum(r.status == 'DUPLICATE' for r in results), 7)
        self.assertEqual(len(self.calls), 1)

    def test_stale_outside_count_cannot_restore_monthly_budget(self):
        first = self.signal(1)
        self.ledger.claim(first)
        self.assertIsNotNone(self.ledger.reserve(first, Quota('2026-11', 95, 9), 'material_events'))
        second = self.signal(2)
        self.ledger.claim(second)
        self.assertIsNone(self.ledger.reserve(second, self.quota, 'material_events'))

    def test_invalid_ledger_cannot_trigger_provider_or_be_overwritten(self):
        corrupt = Path(self.temp.name) / 'corrupt.sqlite3'
        original = b'not a SQLite ledger'
        corrupt.write_bytes(original)
        result = investigate(Ledger(corrupt, self.clock), self.signal(), lambda *_: None,
                             self.vendor, self.quota)
        self.assertEqual(result.status, 'LEDGER_UNAVAILABLE')
        self.assertEqual(self.calls, [])
        self.assertEqual(corrupt.read_bytes(), original)

    def test_bootstrap_is_disabled_and_unknown_quota_does_not_initialize(self):
        fresh = Path(self.temp.name) / 'fresh.sqlite3'
        with self.assertRaises(ValueError):
            Ledger.initialize(fresh, self.clock, None)
        self.assertFalse(fresh.exists())
        disabled = Ledger.initialize(fresh, self.clock, self.quota)
        result = investigate(disabled, self.signal(), lambda *_: None, self.vendor, self.quota)
        self.assertEqual((result.status, result.attempts), ('DISABLED', 0))
        self.assertEqual(self.calls, [])

    def test_initialize_never_overwrites_existing_ledger(self):
        with self.assertRaises(FileExistsError):
            Ledger.initialize(self.path, self.clock, Quota('2026-11', 100, 0))


if __name__ == '__main__':
    unittest.main()
