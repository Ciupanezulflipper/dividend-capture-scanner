"""Explicit, bounded SEC and QuantisNow transports; no startup or live runner."""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from http.client import HTTPSConnection, HTTPException
from zoneinfo import ZoneInfo

from tools.quantisnow_research import Evidence, Quota, Signal


class ProviderError(Exception):
    """Sanitized provider failure; never includes credentials or response bodies."""


_HOSTS = {'data.sec.gov', 'www.sec.gov', 'www.quantisnow.com'}
_FORMS = {'10-K', '10-Q', '8-K', '10-K/A', '10-Q/A', '8-K/A'}
_ACC = re.compile(r'[0-9]{10}-[0-9]{2}-[0-9]{6}')
_DOC = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\.(?:htm|html|txt)')
_SEC_LOCK = threading.Lock()
_sec_last = 0.0


class Transport:
    def request(self, host, path, *, headers, body=None):
        global _sec_last
        if host not in _HOSTS or not path.startswith('/') or path.startswith('//'):
            raise ProviderError('Endpoint not allowed')
        if host != 'www.quantisnow.com' and any(k.lower() == 'authorization' for k in headers):
            raise ProviderError('Credential destination not allowed')
        if host != 'www.quantisnow.com':
            with _SEC_LOCK:
                time.sleep(max(0, 1 - (time.monotonic() - _sec_last)))
                _sec_last = time.monotonic()
        connection = HTTPSConnection(host, timeout=20)
        try:
            payload = None if body is None else json.dumps(body).encode()
            connection.request('GET' if body is None else 'POST', path, body=payload, headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                raise ProviderError(f'Provider HTTP {response.status}')
            raw = response.read(32 * 1024 * 1024 + 1)
            if len(raw) > 32 * 1024 * 1024:
                raise ProviderError('Response exceeds size limit')
            return raw
        except (OSError, HTTPException, ValueError):
            raise ProviderError('Provider transport failed') from None
        finally:
            connection.close()


def _json(raw):
    try:
        result = json.loads(raw)
        if isinstance(result, dict):
            return result
    except (ValueError, TypeError):
        pass
    raise ProviderError('Invalid provider JSON')


def _cik(value):
    value = str(value)
    if not re.fullmatch(r'[0-9]{1,10}', value) or int(value) == 0:
        raise ProviderError('Invalid issuer identifier')
    return str(int(value))


@dataclass(frozen=True)
class Usage:
    credits: int
    calls_utc_month: int

    def quota(self, now, *, outside_attempts):
        """Outside attempts must be independently reconciled for the Romanian month."""
        if now.utcoffset() is None:
            raise ValueError('Aware datetime required')
        month = now.astimezone(ZoneInfo('Europe/Bucharest')).strftime('%Y-%m')
        quota = Quota(month, self.credits, outside_attempts)
        if not quota.valid_for(month):
            raise ValueError('Invalid reconciled quota')
        return quota


class QuantisNow:
    def __init__(self, key, transport=None):
        if not isinstance(key, str) or not re.fullmatch(r'qs_[A-Za-z0-9_-]+', key):
            raise ValueError('A dedicated API key is required')
        self._headers = {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}
        self._http = transport if transport is not None else Transport()
        self._remaining = 0
        self._checked_at = None
        self._lock = threading.Lock()

    def usage(self):
        with self._lock:
            self._remaining = 0
            self._checked_at = None
            data = _json(self._http.request('www.quantisnow.com', '/api/v1/usage', headers=self._headers))
            credits, calls, limit = data.get('credits'), data.get('callsThisMonth'), data.get('callsPerMonth')
            if (data.get('plan') != 'free' or type(limit) is not int or limit != 0
                    or type(credits) is not int or not 0 <= credits <= 100
                    or type(calls) is not int or not 0 <= calls <= 100):
                raise ProviderError('Free-account usage not verified')
            self._remaining = credits
            self._checked_at = time.monotonic()
            return Usage(credits, calls)

    def search(self, signal: Signal, purpose):
        """Exactly one metered request; caller must reserve through Ledger first."""
        if not isinstance(signal, Signal) or purpose not in ('material_events', 'follow_up'):
            raise ValueError('Invalid search request')
        terms = ('"dividend reduction" OR "dividend suspension" OR "going concern" OR "litigation" OR "impairment"'
                 if purpose == 'material_events' else '"refinancing" OR "covenant" OR "cash flow" OR "guidance"')
        query = f'ticker:{signal.symbol} AND ({terms}) AND filedAt:[* TO {signal.alerted_at.date().isoformat()}]'
        with self._lock:
            if self._remaining <= 0 or self._checked_at is None or time.monotonic() - self._checked_at > 60:
                raise ProviderError('Fresh free usage check required')
            self._remaining -= 1
            try:
                data = _json(self._http.request('www.quantisnow.com', '/api/v1/full-text', headers=self._headers,
                             body={'query': query, 'formTypes': sorted(_FORMS), 'size': 5, 'sort': 'filedAt:desc'}))
                rows = data.get('data')
                if not isinstance(rows, list):
                    raise ProviderError('Invalid search results')
                # Retain only untrusted discovery identifiers, never vendor text or URLs.
                return tuple(dict.fromkeys(row['accessionNo'] for row in rows[:5]
                             if isinstance(row, dict) and _ACC.fullmatch(str(row.get('accessionNo', '')))
                             and _cik(row.get('cik')) == signal.cik))
            except Exception:
                self._remaining = 0
                self._checked_at = None
                raise ProviderError('Discovery failed; reconcile usage before further calls') from None


@dataclass(frozen=True)
class Filing:
    cik: str
    accession: str
    accepted_at: datetime
    form: str
    document: str

    @property
    def path(self):
        if (_cik(self.cik) != self.cik or not _ACC.fullmatch(self.accession)
                or not _DOC.fullmatch(self.document) or self.form not in _FORMS):
            raise ProviderError('Unsafe filing reference')
        return f'/Archives/edgar/data/{self.cik}/{self.accession.replace("-", "")}/{self.document}'

    @property
    def url(self):
        return 'https://www.sec.gov' + self.path


class SEC:
    def __init__(self, user_agent, transport=None):
        if not isinstance(user_agent, str) or '@' not in user_agent or '\n' in user_agent or '\r' in user_agent:
            raise ValueError('Identify your application and contact email to SEC')
        self._headers = {'User-Agent': user_agent, 'Accept-Encoding': 'identity'}
        self._http = transport if transport is not None else Transport()

    def _get(self, host, path):
        return self._http.request(host, path, headers=self._headers)

    def filings(self, signal: Signal):
        data = _json(self._get('data.sec.gov', f'/submissions/CIK{int(signal.cik):010d}.json'))
        if (_cik(data.get('cik')) != signal.cik or not isinstance(data.get('tickers'), list)
                or signal.symbol not in data['tickers']):
            raise ProviderError('SEC issuer identity mismatch')
        try:
            recent = data['filings']['recent']
            cols = [recent[k] for k in ('accessionNumber', 'acceptanceDateTime', 'form', 'primaryDocument')]
            if not all(isinstance(c, list) for c in cols) or len({len(c) for c in cols}) != 1:
                raise ValueError
            result = []
            for accession, accepted, form, document in zip(*cols):
                if form not in _FORMS:
                    continue
                timestamp = datetime.fromisoformat(accepted.replace('Z', '+00:00'))
                if timestamp.utcoffset() is None:
                    raise ValueError
                timestamp = timestamp.astimezone(timezone.utc)
                if timestamp > signal.alerted_at:
                    continue
                filing = Filing(signal.cik, accession, timestamp, form, document)
                _ = filing.path
                result.append(filing)
            return tuple(sorted(result, key=lambda f: f.accepted_at, reverse=True))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ProviderError('Invalid SEC filing metadata') from None

    def document(self, filing: Filing):
        return self._get('www.sec.gov', filing.path)

    def financials(self, filing: Filing, start, end):
        """Exact US GAAP USD period/accession; no fallback to other periods or tags."""
        _ = filing.path
        if date.fromisoformat(start) >= date.fromisoformat(end):
            raise ValueError('Invalid reporting period')
        data = _json(self._get('data.sec.gov', f'/api/xbrl/companyfacts/CIK{int(filing.cik):010d}.json'))
        if _cik(data.get('cik')) != filing.cik:
            raise ProviderError('SEC facts issuer mismatch')
        facts = data.get('facts', {}).get('us-gaap', {})
        tags = {'operating_cash_flow': 'NetCashProvidedByUsedInOperatingActivities',
                'capital_expenditure': 'PaymentsToAcquirePropertyPlantAndEquipment',
                'dividends_paid': 'PaymentsOfDividends', 'net_income': 'NetIncomeLoss'}
        result = {}
        for name, tag in tags.items():
            rows = facts.get(tag, {}).get('units', {}).get('USD', [])
            values = {r['val'] for r in rows if isinstance(r, dict) and r.get('accn') == filing.accession
                      and r.get('form') == filing.form and r.get('start') == start and r.get('end') == end
                      and type(r.get('val')) is int}
            result[name] = next(iter(values)) if len(values) == 1 else None
        return result

    def review_adapter(self, reviewer):
        """Reviewer explicitly inspects original SEC document; no automatic scoring."""
        event_key = None
        filings = ()
        reviewed = set()

        def review(signal, hints):
            nonlocal event_key, filings
            if event_key is None:
                filings = self.filings(signal)
                event_key = signal.key
            if signal.key != event_key:
                raise ProviderError('Create a separate reviewer for each investigation')
            accessions = {a for group in hints if isinstance(group, tuple) for a in group if isinstance(a, str)}
            candidates = [f for f in filings if f.accession in accessions] if hints else list(filings[:1])
            for filing in [f for f in candidates if f.accession not in reviewed][:2]:
                reviewed.add(filing.accession)
                assessment = reviewer(filing, self.document(filing))
                if assessment is None:
                    continue
                risk, finding = assessment
                if risk in ('LOW', 'MEDIUM', 'HIGH') and isinstance(finding, str) and finding.strip():
                    return Evidence(filing.cik, filing.accession, filing.accepted_at, filing.url, risk, finding)
            return None
        return review
