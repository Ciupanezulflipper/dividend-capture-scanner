# P1 unattended profitability controller — release candidate, 2026-12-15

## Scope and evidence

Implements the controller side of the founder-approved [P1 automation requirements in PR #35](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/35), within existing PR #37. The offline tracker, performance evaluator, Telegram transport and previous focused fixtures are unchanged. The accepted [46-record checkpoint](DQP_INCREMENTAL_PERFORMANCE_2026-12-15.md), PR #36, is the seed. No scanner, thresholds, brokerage integration or existing scheduler changes. No actual market requests, Telegram sends or runtime archive pushes in this implementation session. Strategy remains HOLD.

New files:
- `tools/dqp_unattended_controller.py`: cache-aware single-cycle controller, CLI, state/receipt journal, milestone and weekly messages, private export staging.
- `tests/test_dqp_unattended_controller.py`, `tests/test_dqp_unattended_release.py`, `tests/test_dqp_unattended_export.py`: offline fixtures and fault-path tests.

Focused verification in isolated Windows worktree `.runtime/p1-integration-20261211`:
`python -B -m unittest discover -s tests -p "test_dqp_unattended_*.py" -v` — final 18/18 PASS, child exit 0. First suite failed before implementation; boundary suite then exposed four concrete defects (unexpected future bars, incomplete prior batch reuse, benchmark split and missing degraded weekly disclosure), all corrected. Export tests initially failed because the manifest contract was absent; final suite passed. No rerun of the accepted full historical evaluation or pre-existing test suites. CLI help passed.

Actual accepted private seed/cache/calendar/archive hashes independently matched the December 15 receipt. One isolated offline controller replay of cutoff December 9 and its idempotent repeat preserved all 46 records (40 FROZEN, two EXCLUDED, four ACTIVE); 21 positive total returns and 20 benchmark outperformance cases unchanged. No provider or Telegram callback invoked; all staged artifact and manifest hashes matched. Future December alerts were not scored before their observation window. No original evidence overwritten.

Validated source SHA-256: `02300135aa307eb1a85a6d3e4e90adde0a91897b3b566c9937a24479c846273f`.
Fixture SHA-256 values:
- controller: `0495706f59c123df66e2750895ad88ee9f436f57273cdb56c00027bf612a85db`
- release: `35d95a69fd92a7537da7ceda59a4b05dcc5bd2568f52e8e3685c854b872b5a18`
- export: `1bff8bbccced92b305f9e6fdc704ad475fc40917a65fdf3599b9f62cc3b47b36`

## Controller behavior

- Read a stable identical primary/last-good history pair without invoking recovery; recovery marker or changed prior entry stops execution.
- Select last prior completed exchange session in New York; explicit verified calendar JSON contains `sessions` (sorted ISO dates), `valid_through` (verified horizon including holidays), and `source` (authoritative exchange calendar reference). Supply and pin SHA-256. No inferred weekday-only calendar and no current-session bar.
- Retain the immutable seed and every previously accepted outcome. Plan only missing required symbol/session observations for active windows, with SPY as needed. One rectangular free yfinance batch per cutoff, no explicit retries or individual fallback; a rectangular batch can include overlapping observations, checked against cache. Limit 64 active records, 65 symbols, 60 calendar days per batch. Existing cache reused, no full-cohort retrieval. Library may issue multiple HTTP requests internally. Partial responses remain DEGRADED/unknown, not losing trades.
- Exclusive process lock. Durable request intent before network; checksum-verified response receipt; same-cutoff replay uses saved data. Unknown request outcome is never automatically retried on that cutoff. A saved interrupted prior batch blocks later retrieval until reconciled/resumed. Conflicting observations, benchmark split or checksum mismatch fail closed. No auto-delete/recovery of stale locks. Keep private evidence under dedicated ignored `.runtime` root. Local size limit 64 MiB and 366 run-directory limit; stop before exceeding configured retention rather than silently deleting. Existing remote archive limits remain separate.
- Material milestone messages use the established Telegram transport with performance-specific kinds (no signal retry policy); require HTTP 200 and verified API success. Persist intent before send, record sanitized receipt, never automatically resend uncertain outcomes. At-most-once attempts, not guaranteed exactly-once delivery across network failure. Seed milestones are suppressed; new milestones grouped in batches of 25; weekly cumulative summary on last completed session of a verified week, including DEGRADED status. No actual trade/fill claim. Historical uncertain receipts remain visible and require targeted reconciliation; no automatic retry.
- Explicit `--enable-network` and `--enable-telegram` gates; absent flags mean no calls to those services. CLI exits 2 on degraded/unknown delivery or stopped operation. Scheduler health must distinguish a locally completed evaluation from delivered messages.

## Private evidence export handoff

The controller produces a private local `export-ready/` tree with content-addressed allowlisted `evaluation.json`, sanitized per-signal `state.json`, and `delivery.json` files under `artifacts/<sha256>/<name>`. Each immutable `performance/<cutoff>/<manifest-sha256>.json` references the exact paths and hashes. The manifest is written last; no raw price CSV, credentials, raw response text, logs or complete local cache are exported. Conflicting publication versions remain separate. The sanitized state includes the full signal inventory and derived performance fields, not private arbitrary extra input keys. Local state hash is separately retained.

The existing V2 archive exporter is device-local and not in GitHub; its current archive contract accepts scanner-day manifests and history only. Before enabling P1, the owner must inspect and extend that existing writer's allowlist to consume only the manifest-referenced P1 JSON artifacts, verify hashes and size limits, preserve scanner/history output, and copy into the existing PRIVATE runtime-evidence branch. No second archive writer, no public artifact commits, no independent uploader. The local bundle handoff is implemented and tested; actual V2 synchronization is NOT yet verified.

## Deployment and natural acceptance gates

This is an offline-qualified source candidate, not an installed service. Merge/source review is distinct from release.

1. Reconcile/merge requirements PR #35 and this PR through founder-controlled merges. Confirm exact source and runtime dependencies on Termux; preserve existing 10:00 NY scanner and 13:30 NY evidence export. Do not use the legacy installer that may remove export entries. Keep existing cron boot supervision.
2. Transfer the accepted seed state and combined market cache from the local private December 15 evidence directory, without exposing raw vendor bars publicly. Pin their SHA-256 values from PR #36. Provision an authoritative exchange calendar extending beyond deployment date and containing every required historical anchor; verify its SHA-256. Keep these inputs private and immutable.
3. Choose a dedicated private controller root (e.g. `.runtime/p1/controller`) and verify available disk and existing archive safety limits. Verify the device-local exporter integration described above. Preserve rollback by disabling only the new entry; never reset history or delete evidence.
4. Proposed timing, not installed or separately approved: one weekday 08:30 America/New_York run before the scanner, allowing completed prior-day bars and separation from the existing 10:00/13:30 tasks. Use an overall timeout, one process, and existing credentials from the runtime `.env`; do not log them. Exact invocation:
   `python -B tools/dqp_unattended_controller.py --private-root PRIVATE_CONTROLLER_ROOT --seed-state PRIVATE_SEED_STATE --seed-state-sha256 SEED_SHA --seed-bars PRIVATE_SEED_BARS --seed-bars-sha256 BARS_SHA --calendar VERIFIED_CALENDAR --calendar-sha256 CALENDAR_SHA --enable-network --enable-telegram`
   Substitute verified local paths and hashes. No scheduler installation performed here. Do not run a manual duplicate scanner or use the legacy installer.
5. On the first naturally scheduled completed-session run, verify controller start/completion evidence, one bounded request or cache-only path, stable history, correct incremental state, delivery journal, and private manifest/artifact hashes after the existing export. A run with missing data is not a profitability loss; a successful local bundle is not proof of remote upload. Confirm an actual weekly report on the natural weekly boundary and a material milestone only when one naturally occurs. Keep P1 operational acceptance open until scheduler, export and delivery gates are independently evidenced. No extra paid services or trading authorization.

Next action: prepare the bounded device-side deployment package with verified calendar, seed inputs and the existing V2 exporter allowlist; then founder-authorized deployment and natural acceptance. Obsidian reconciliation remains a documentation checkpoint, not a second control layer.
