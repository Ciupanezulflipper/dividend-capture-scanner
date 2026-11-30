# QuantisNow research controller — offline foundation

Status: OFFLINE CONTROLLER ONLY. Disabled by default; no live provider or production integration. **Live activation HOLD:** the implemented lifetime-credit assumption conflicts with founder-reported monthly top-ups; direct API usage checks returned HTTP 403. The contract below describes current code, not verified vendor policy.

Approved policy: [QuantisNow financial investigator decision](DECISION_2026-11-30_QUANTISNOW_RESEARCH_PILOT.md).

## Contract and operating boundary

- `tools/quantisnow_research.py` is an independent, standard-library module. It does not import scanner, Telegram, history, network clients or scheduling code.
- `Ledger.initialize(path, clock, quota)` explicitly creates one SQLite ledger, initially disabled. Use an ignored runtime path (for example `.runtime/quantisnow_research.sqlite3`); the parent directory must already exist. Never recreate a missing, corrupt, or uncertain live ledger from estimates. No real ledger is initialized by this implementation.
- `Quota(month, remaining, outside_attempts)` must come from a reconciled free-account snapshot. `month` is `YYYY-MM` in Europe/Bucharest; `remaining` is actual remaining one-time free credits; `outside_attempts` is the verified current-month count not already reserved by this ledger. All other account use must be reconciled before dispatch. The reported five November qualification calls and dashboard 4/10 balance do not reconcile; the former 95-credit estimate is superseded and must not be used. Use one authoritative ledger per account; independent ledgers or direct vendor calls bypass its protection.
- `Ledger.set_enabled(True)` is an explicit operation, not a production startup action. Disabling blocks future claims and reservations; a request already reserved or in flight cannot be recalled. No background process exists.
- `Signal(symbol, cik, alerted_at)` is the caller-supplied, preselected event (timezone-aware timestamp). The caller must verify eligibility and issuer identity. The normalized symbol, CIK and UTC timestamp form its durable deduplication key. A claim is never automatically replayed, even after a crash.
- `investigate(ledger, signal, sec, quantis, quota=None, follow_up=False)` accepts synchronous adapters. `sec(signal, hints)` first checks free official SEC evidence, and may verify additional vendor discovery hints. `quantis(signal, purpose)` must attempt exactly one free request, without internal retries, paid access or hidden calls. The optional follow-up is explicitly requested and distinct from the initial discovery; a failed vendor request is not retried.
- SQLite immediate transactions reserve and debit credits before any vendor attempt, even when the request fails or its outcome is uncertain. A reservation counts in its local calendar month. Outside usage floors and lifetime free-credit counts never increase available budget when a stale snapshot is supplied. Calendar rollover does not replenish the lifetime allocation. Keep dispatch synchronous and immediate after reservation; reconcile any boundary ambiguity conservatively.
- `Evidence` must be supplied by the trusted SEC adapter after inspecting the original source. The controller checks CIK, accession, SEC archive URL, filing acceptance timestamp (not later than the signal), risk class and finding. Those metadata checks do not independently verify the financial claim. The SEC adapter must validate original document content, periods, units, source links and issuer, treat all vendor hints as untrusted, and return no conclusion if evidence is incomplete. The controller never turns vendor-only content into a verified rating.
- `Result` returns status, charged attempts, and optional SEC evidence. UNKNOWN is not LOW risk. The ledger stores normalized event keys, timestamps, month, purpose and attempt outcome; not credentials, vendor payloads or research findings. A durable result cache, issuer/accession reuse, verified quota acquisition, real SEC/QuantisNow adapters, and event integration remain future work. No automatic trade, signal rejection, notification, history or production change is authorized.

## Verification

Focused offline command (repository root):

```sh
python -W error::ResourceWarning -m unittest discover -s tests -p test_quantisnow_research.py -v
python -m py_compile tools/quantisnow_research.py tests/test_quantisnow_research.py
```

2026-11-30 isolated sandbox: 18 tests passed; syntax compilation passed. The initial contract tests observed failures before implementation. These tests use temporary SQLite databases, injected clocks and fake provider adapters; they consume no API calls. The entire existing repository suite was not run. The module requires Python with SQLite and Europe/Bucharest zoneinfo data; absent timezone data blocks vendor dispatch. No production state or dependency installation was touched.

## Release gate

Offline module merged in PR #29; adapter module merged in PR #30. No live use authorized. Before any future founder-authorized activation, reconcile vendor quota/top-up semantics and external usage, adapt the lifetime-credit assumptions if needed, verify a single authoritative ledger, original SEC adapter behavior, licensing and one-call/no-retry transport. Obtain founder approval for live adapter implementation/validation and any later event integration. Do not repeat the completed JNJ qualification.
