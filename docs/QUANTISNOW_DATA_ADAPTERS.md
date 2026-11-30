# DQP research — SEC and QuantisNow data adapters

Status: offline validated only. No live ledger, scheduler, or production integration. Post-merge manual usage-only verification with a privately entered key repeatedly returned HTTP 403; no successful direct API validation. HOLD. Do not repeat authentication attempts.

Base: merged offline controller (PR #29, main `30d1b3f5c51b1f54297fbff094facc80aeebb16e`). Follow [approved policy](DECISION_2026-11-30_QUANTISNOW_RESEARCH_PILOT.md) and [controller contract](QUANTISNOW_RESEARCH_CONTROLLER.md).

## Interfaces and boundaries

- `tools/quantisnow_adapters.py` uses standard-library HTTPS with TLS verification, bounded response size, a 20-second socket timeout, fixed provider hosts, no redirects, and no automatic retries. SEC requests are spaced at least one second apart within one process. Do not run parallel processes that evade SEC fair-access rules.
- `QuantisNow(key).usage()` reads the documented free `/api/v1/usage` endpoint; a free plan with zero monthly paid calls and valid credit/count fields is required. This is a free account capability, not a verified live entitlement. Obtain the key from the provider's keys page and inject it from a secure runtime environment; never put it into Git, chat, command-line arguments, or logs.
- `Usage.quota(now, outside_attempts=...)` constructs the controller quota only after explicit reconciliation by the operator. Vendor `callsThisMonth` is UTC-based and does not establish the Romanian-month external count or account-wide exclusivity. Reconcile website/MCP/API usage and the existing five reported pilot attempts; the former 95-credit estimate is superseded; the founder-reported 4/10 balance and UTC monthly top-up are not reconciled against actual usage. Do not assume a paid website plan is absent merely from the API plan field. Keep one authoritative ledger, prevent out-of-band use, and check actual free balance before enabling dispatch.
- `QuantisNow.search(signal, purpose)` makes one bounded full-text search after a fresh usage check (60 seconds). It returns only untrusted issuer-matched accession identifiers, not findings; failure blocks further searches until a new usage check. It must be called only through the controller after a durable budget reservation. The adapter's in-memory preflight is not a replacement for the persistent monthly/lifetime caps. No standalone live runner is supplied. The query's date bound is not an acceptance-time guarantee; SEC metadata must establish the cutoff.
- `SEC(user_agent)` requires an application identifier and contact email; `filings(signal)` reads the recent submissions list, checks current ticker/CIK, restricts to relevant forms and excludes filings accepted after the signal. Older archived submissions and historical ticker mapping are not covered; missing data is UNKNOWN, never evidence of safety.
- `SEC.document(filing)` retrieves the SEC primary document using a locally constructed path; no vendor-supplied URLs are followed. `financials(filing, start, end)` retrieves exact US-GAAP USD values from SEC companyfacts for the same accession, form and dates. Missing, ambiguous, non-integer or unsupported tags return UNKNOWN (`None`). Values require original-filing verification before drawing conclusions; quarterly values are never substituted for nine-month values. No automatic payout ratio or risk judgment is supplied.
- `SEC.review_adapter(reviewer)` builds one per-investigation callback compatible with `investigate`. It checks one recent original first and at most two previously unreviewed originals for each vendor-hint stage, reusing submissions metadata. A trusted reviewer must explicitly inspect original content and return a supported `(risk, finding)` or `None`; no reviewer, no automatic LOW. The reviewer is not implemented or enabled by this change. Durable cross-investigation evidence reuse and review/report workflow remain separate work.

## Verification

Focused isolated tests: `python -W error::ResourceWarning -m unittest discover -s tests -p 'test_quantisnow*.py' -v` — 29 passed (18 controller, 11 adapter). Syntax: `python -m py_compile tools/quantisnow_adapters.py tests/test_quantisnow_adapters.py` — passed. All external transport responses were mocked; no SEC/QuantisNow request made. Full repository suite not run; only new files added. Initial tests failed against a not-implemented skeleton (not a complete strict red/green cycle).

## Sources and next gate

- https://www.quantisnow.com/sec-api/getting-started (API key, full-text and usage response schema)
- https://www.quantisnow.com/sec-api/pricing (public pricing; account-specific quota policy unresolved)
- https://www.quantisnow.com/sec-api/keys (key management)
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces (submissions/companyfacts)
- https://www.sec.gov/about/developer-resources (fair access)

PR #30 merged; manual usage-only preflight failed with HTTP 403. Close qualification; no repeat attempts. Live API activation remains HOLD pending future founder authorization and verified account-specific access/quota semantics. Vendor terms, reviewer/reporting, live adapter validation and event-trigger integration remain gated. Do not repeat the JNJ qualification. Do not activate unattended research or change scanner behavior.
