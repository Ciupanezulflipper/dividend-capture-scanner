import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from tools.quantisnow_adapters import ProviderError, QuantisNow, SEC, Transport
from tools.quantisnow_research import Ledger, Signal, investigate

UTC = timezone.utc
NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
SIGNAL = Signal('JNJ', '200406', NOW)
ACC = '0000200406-26-000197'
USAGE = dict(plan='free', callsPerMonth=0, callsThisMonth=5, credits=95)


class Fake:
    def __init__(self, *replies):
        self.replies = iter(replies)
        self.calls = []

    def request(self, host, path, *, headers, body=None):
        self.calls.append((host, path, headers, body))
        result = next(self.replies)
        if isinstance(result, Exception):
            raise result
        return result if isinstance(result, bytes) else json.dumps(result).encode()


def submissions():
    return dict(cik=200406, tickers=['JNJ'], filings={'recent': {
        'accessionNumber': [ACC, '0000200406-26-000198'],
        'acceptanceDateTime': ['2026-10-21T20:18:47Z', '2026-12-01T12:00:00Z'],
        'form': ['10-Q', '8-K'], 'primaryDocument': ['jnj-20260927.htm', 'future.htm']}})


class AdapterTests(unittest.TestCase):
    def test_usage_free_and_explicit_reconciliation(self):
        http = Fake(USAGE)
        client = QuantisNow('qs_fixture', http)
        usage = client.usage()
        self.assertEqual((usage.credits, usage.calls_utc_month), (95, 5))
        q = usage.quota(NOW, outside_attempts=5)
        self.assertEqual((q.month, q.remaining, q.outside_attempts), ('2026-11', 95, 5))
        self.assertEqual(http.calls[0][:2], ('www.quantisnow.com', '/api/v1/usage'))
        self.assertIsNone(http.calls[0][3])

    def test_unknown_or_paid_usage_blocks(self):
        for reply in ({}, dict(USAGE, plan='hobby'), dict(USAGE, callsPerMonth=10), dict(USAGE, credits=True)):
            with self.subTest(reply=reply), self.assertRaises(ProviderError):
                QuantisNow('qs_fixture', Fake(reply)).usage()

    def test_search_requires_usage_and_sends_one_bounded_request(self):
        http = Fake(USAGE, {'data': [{'accessionNo': ACC, 'cik': '200406'}]})
        client = QuantisNow('qs_fixture', http)
        with self.assertRaises(ProviderError):
            client.search(SIGNAL, 'material_events')
        self.assertEqual(http.calls, [])
        client.usage()
        self.assertEqual(client.search(SIGNAL, 'material_events'), (ACC,))
        self.assertEqual(len(http.calls), 2)
        host, path, headers, body = http.calls[-1]
        self.assertEqual((host, path), ('www.quantisnow.com', '/api/v1/full-text'))
        self.assertIn('ticker:JNJ', body['query'])
        self.assertEqual(body['size'], 5)
        self.assertEqual(headers['Authorization'], 'Bearer qs_fixture')

    def test_no_retry_after_failure_and_exhausted_usage(self):
        http = Fake(USAGE, ProviderError('offline'))
        client = QuantisNow('qs_fixture', http)
        client.usage()
        with self.assertRaises(ProviderError): client.search(SIGNAL, 'material_events')
        with self.assertRaises(ProviderError): client.search(SIGNAL, 'follow_up')
        self.assertEqual(len(http.calls), 2)
        http = Fake(dict(USAGE, credits=0))
        client = QuantisNow('qs_fixture', http)
        client.usage()
        with self.assertRaises(ProviderError): client.search(SIGNAL, 'material_events')
        self.assertEqual(len(http.calls), 1)

    def test_sec_filters_future_and_builds_original_url(self):
        http = Fake(submissions(), b'<html>Original filing</html>')
        client = SEC('DQP test contact test@example.com', http)
        filings = client.filings(SIGNAL)
        self.assertEqual([x.accession for x in filings], [ACC])
        self.assertEqual(client.document(filings[0]), b'<html>Original filing</html>')
        self.assertEqual(http.calls[-1][:2], ('www.sec.gov', '/Archives/edgar/data/200406/000020040626000197/jnj-20260927.htm'))
        self.assertNotIn('Authorization', http.calls[-1][2])

    def test_sec_wrong_issuer_and_unsafe_filename(self):
        wrong = dict(submissions(), cik=123)
        unsafe = submissions()
        unsafe['filings']['recent']['primaryDocument'][0] = '../../evil.htm'
        for reply in (wrong, unsafe):
            with self.subTest(reply=reply), self.assertRaises(ProviderError):
                SEC('DQP test contact test@example.com', Fake(reply)).filings(SIGNAL)

    def test_financial_facts_exact_period_accession_currency_and_conflict(self):
        def row(val, **kw):
            return dict({'start':'2025-12-29','end':'2026-09-27','accn':ACC,'form':'10-Q','val':val}, **kw)
        def tag(*rows): return {'units': {'USD': list(rows)}}
        facts = {'cik':200406,'facts':{'us-gaap':{
            'NetCashProvidedByUsedInOperatingActivities':tag(row(18850),row(7720,start='2026-06-29')),
            'PaymentsToAcquirePropertyPlantAndEquipment':tag(row(3732),row(4000,accn='other')),
            'PaymentsOfDividends':tag(row(9585),row(9999)),
            'NetIncomeLoss':tag(row(10979))}}}
        http = Fake(submissions(), facts)
        client = SEC('DQP test contact test@example.com', http)
        filing = client.filings(SIGNAL)[0]
        values = client.financials(filing, '2025-12-29', '2026-09-27')
        self.assertEqual(values, {'operating_cash_flow':18850,'capital_expenditure':3732,'dividends_paid':None,'net_income':10979})
        self.assertEqual(http.calls[-1][:2], ('data.sec.gov','/api/xbrl/companyfacts/CIK0000200406.json'))

    def test_redirect_refused_without_second_request(self):
        with patch('tools.quantisnow_adapters.HTTPSConnection') as factory:
            connection = factory.return_value
            response = connection.getresponse.return_value
            response.status = 302
            with self.assertRaises(ProviderError):
                Transport().request('www.quantisnow.com','/api/v1/usage',headers={'Authorization':'Bearer qs_fixture'})
            connection.request.assert_called_once()
            connection.close.assert_called_once()

    def test_reviewer_reuses_metadata_and_does_not_redownload(self):
        http = Fake(submissions(), b'Original filing')
        client = SEC('DQP test contact test@example.com', http)
        observed = []
        def reviewer(filing, raw):
            observed.append((filing.accession, raw))
            return None
        review = client.review_adapter(reviewer)
        self.assertIsNone(review(SIGNAL, ()))
        self.assertIsNone(review(SIGNAL, ((ACC,),)))
        self.assertIsNone(review(SIGNAL, ((),)))
        self.assertEqual(observed, [(ACC, b'Original filing')])
        self.assertEqual(len(http.calls), 2)

    def test_explicit_reviewer_evidence_uses_original_sec_source(self):
        http = Fake(submissions(), b'Original filing')
        client = SEC('DQP test contact test@example.com', http)
        review = client.review_adapter(lambda filing, raw: ('MEDIUM', 'Reviewed original') if raw == b'Original filing' else None)
        result = review(SIGNAL, ())
        self.assertEqual(result.risk, 'MEDIUM')
        self.assertEqual(result.accession, ACC)
        self.assertTrue(result.url.startswith('https://www.sec.gov/Archives/edgar/data/200406/'))

    def test_controller_requires_original_verification_and_counts_search(self):
        http = Fake(USAGE, {'data':[{'accessionNo':ACC,'cik':'200406'}]})
        client = QuantisNow('qs_fixture',http)
        q = client.usage().quota(NOW,outside_attempts=5)
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger.initialize(Path(tmp)/'ledger.sqlite3',lambda: NOW,q)
            ledger.set_enabled(True)
            result = investigate(ledger,SIGNAL,lambda *_:None,client.search,q)
            self.assertEqual((result.status,result.attempts,result.evidence),('UNKNOWN',1,None))
            self.assertEqual(len(http.calls),2)


if __name__ == '__main__': unittest.main()
