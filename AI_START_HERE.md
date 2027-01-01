# DQP — AI START HERE

Last reconciled: 2027-01-01. **OPERATIONS: MONITOR / P1 DEGRADED. STRATEGY: UNPROVEN/HOLD.**

Read the [January 1 reliability checkpoint](https://github.com/Ciupanezulflipper/dividend-capture-scanner/blob/main/docs/DQP_CHECKPOINT_2027-01-01.md) first. Dec24 P1 recovery and W52 weekly/milestone delivery independently verified; remote archive caught up. Dec31 P1 degraded again, 27 missing symbol-sessions, two uncertain weekly receipts preserved. Scanner Dec29 provider collapse, Dec30/31 successful recovery, Jan1 network preflight failed on market holiday. 51 records, 40 mature, 9 active, 2 excluded. Next: targeted calendar/connectivity reliability package proposal; no manual reruns, threshold changes, additional paid services or live trades. Detailed remote shadow export, risk coverage, P2/P3 remain pending.

## Preserved December 23 continuity and earlier history

All previous status statements are historical and superseded by the January 1 checkpoint.

# DQP — AI START HERE

Last reconciled: 2026-12-23. **OPERATIONS: MONITOR / P1 DATA DEGRADED; STRATEGY: UNPROVEN/HOLD.**

Read the [December 23 shipboard recovery checkpoint](https://github.com/Ciupanezulflipper/dividend-capture-scanner/blob/main/docs/DQP_CHECKPOINT_2026-12-23.md) first. Shadow reporting installed and activated December 17 (founder device receipt), natural detailed artifact acceptance pending. Scanner recovered December 23 after three network-preflight failures; 51 history records (40 mature, 7 previously active, 2 new awaiting evaluation, 2 excluded). Latest archived P1 cutoff Dec22 DEGRADED, 32 missing symbol-session observations, one unconfirmed weekly delivery; preserve existing catch-up and no resend. Next action read-only local shadow evidence check, then natural P1 recovery. No manual scanner rerun, threshold changes, new paid services or live trades. Full remote shadow reporting, full-universe data and P3 pending. Preserve [December 17 checkpoint](https://github.com/Ciupanezulflipper/dividend-capture-scanner/blob/main/docs/DQP_CHECKPOINT_2026-12-17.md) and prior evidence.

## Historical record — prior checkpoint (not current instructions)

The following text is retained for historical evidence only. Any stale status, counts, next steps or scope statements are superseded by the December 23 checkpoint above; locked decisions and incident evidence remain in force.

Last reviewed: 2026-12-11. December 1–10 startup recovery accepted from runtime evidence. Private evidence export backfill verified; first unattended synchronization acceptance pending. Three separate automation requirements agreed, implementation not yet deployed.

## Purpose

This is the authoritative short continuity handoff for the Dividend Quality Pullback Scanner (DQP).

Repository: `Ciupanezulflipper/dividend-capture-scanner`
Runtime: Termux at `/data/data/com.termux/files/home/dividend-capture-scanner`
Default branch: `main`

GitHub plus verified runtime/data evidence are authoritative. Obsidian is a knowledge/navigation mirror and must not override GitHub/runtime evidence.

## Current production/runtime state

- Telegram transient-delivery retry fix is implemented on `main` and deployed to the Termux runtime.
- Implementation commits:
  - `cfb2a2b77062c2da421e0ee53448539545a4678c`
  - `140f1b7905dcc8dadfaf190c03c1d7dc24470799`
- Runtime head verified during the latest reconciliation: `140f1b7905dcc8dadfaf190c03c1d7dc24470799`.
- Runtime worktree was clean in September; November 30 operational export reconfirmed runtime HEAD, not current worktree cleanliness.
- Telegram delivery regression suite previously passed in Termux: **8/8 tests PASS**.
- Required clean-signal Telegram messages retry only on transient `transport_error` failures, with two bounded retries after short delays.
- Telegram API rejections are not retried.
- Signal history is committed only after verified successful Telegram delivery.
- `history.json` and `history.json.last-good` remain the runtime persistence pair.

## Sep 10 ITW incident

On the 2026-09-10 scheduled scan:

- Universe scanned: 503.
- ITW qualified as the one clean signal.
- ITW signal snapshot: price ~268.69, MA200 ~264.88, RSI14 ~34.3, dividend yield ~2.56%, ex-date 2026-09-30.
- Telegram signal delivery failed with a transient connection reset.
- The heartbeat delivered successfully seconds later.
- `history.json` was intentionally not modified because ITW delivery was not verified.

Classification of that occurrence: **QUALIFIED_BUT_DELIVERY_FAILED**.

This incident justified the bounded transport retry fix. No strategy thresholds were changed.

## Sep 11 live validation

The next live run delivered four clean signals successfully:

- ESS
- FRT
- OMC
- WTW

Runtime reconciliation proved:

- all four had `attempted=true`, `delivered=true`, `outcome=delivered`, HTTP 200;
- `history.json` advanced **20 -> 24**;
- `history.json` and `history.json.last-good` were semantically equal;
- no delivered signal was missing from history;
- no failed signal was incorrectly written.

The same run's heartbeat timed out after the four signal deliveries succeeded. Run-level failure reporting was truthful and did not represent signal loss.

## Sep 15 live reconciliation

Three new clean signals were successfully delivered and written:

| Symbol | Runtime alerted_at UTC | Price | Ex-date | Yield % | RSI |
|---|---|---:|---|---:|---:|
| APD | 2026-09-14T14:18:03.977664+00:00 | 291.43 | 2026-10-01 | 2.4843 | 37.77 |
| ITW | 2026-09-14T14:18:04.706713+00:00 | 268.16 | 2026-09-30 | 2.5656 | 37.81 |
| INVH | 2026-09-14T14:18:05.560913+00:00 | 27.54 | 2026-09-24 | 4.3573 | 23.64 |

Structured Telegram evidence:

- APD: delivered=true, outcome=delivered, HTTP 200
- ITW: delivered=true, outcome=delivered, HTTP 200
- INVH: delivered=true, outcome=delivered, HTTP 200
- heartbeat: delivered=true, HTTP 200

KVUE and TROW were correctly skipped as `telegram_clean_only_non_clean_signal`.

History advanced exactly **24 -> 27**.

Primary/backup persistence check:

- `PRIMARY_LASTGOOD_EQUAL = true`
- `PRIMARY_COUNT = 27`
- `LASTGOOD_COUNT = 27`

Important ITW distinction:

- Sep 10 ITW occurrence remains a documented `QUALIFIED_BUT_DELIVERY_FAILED` event.
- Sep 15 ITW was a later valid occurrence, successfully delivered and legitimately written to history.
- Do not collapse the failed Sep 10 occurrence and successful Sep 15 occurrence into one delivery event.

## Sep 16 deduplication proof

Sep 16 `signal_passed=true` rows were:

- APD — HIGH / clean
- FRT — HIGH / clean
- INVH — HIGH / clean
- KVUE — LOW / too close to ex-date
- LRCX — LOW / low-yield + abnormal-drop warning

The clean candidates APD, FRT and INVH were already in history, so no duplicate Telegram signal was sent.

KVUE and LRCX were correctly skipped by the clean-only gate.

The heartbeat delivered successfully with HTTP 200.

Therefore Sep 16 behavior is correct:

- clean candidates: 3
- new clean events: 0
- signal sends: 0
- duplicate sends: 0
- new history writes: 0
- heartbeat: delivered

The heartbeat label `Clean signals` means clean candidates found by that day's scan, not necessarily new Telegram alerts after deduplication.

## Frozen delivered-signal baseline

Historical frozen runtime delivered/tracked history count (September 16): **27**.

A read-only November 30 export verified **42** stored records, primary/last-good byte-identical, all 27 original symbols present, 15 additional symbols. See [November 30 performance evaluation](docs/DQP_PERFORMANCE_EVALUATION_2026-11-30.md): 36 usable mature, 4 pending, 2 mature data-quality exclusions. The separate November 30 operational audit reconciled run/Telegram evidence from November 10–30; see [startup incident](docs/INCIDENT_2026-11-30_CRON_STARTUP.md).

Stored schema:

`alerted_at, days_away, dividend_yield_pct, ex_date, ma, price, rsi, symbol`

Historical 27 tracked symbols (September 16):

`TGT, TRV, WMB, AEE, PCAR, EA, CB, JNJ, NEE, PSA, DVN, BALL, APA, TPL, EOG, REG, TJX, FCX, HUBB, ED, ESS, FRT, OMC, WTW, APD, ITW, INVH`

Additional 15 symbols in the November 30 snapshot: BMY, BXP, CVX, DOC, GD, HST, JPM, MPC, MRSH, PSX, RJF, USB, VLO, VTR, VZ.

Data-quality note: the November 30 export has no `dividend_yield_pct` field for EA, JNJ and ED; earlier evidence reported zero. Preserve the actual snapshots and flag missing values; do not impute or rewrite history.

## Strategy evaluation contract — LOCKED

For every delivered signal, evaluate from the frozen signal price:

1. maximum drawdown after alert;
2. first date price reaches +3% and trading days elapsed;
3. first date price reaches +5% and trading days elapsed;
4. T+1, T+3, T+5, T+10 and T+20 returns;
5. dividend-adjusted total return where applicable;
6. SPY return over identical holding dates.

If +3%/+5% is not reached within 20 trading days, record `NOT_REACHED_T20`.

Portfolio-level metrics:

- +3% hit rate within T+20;
- +5% hit rate within T+20;
- median trading days to +3%/+5%;
- median and worst maximum drawdown;
- T+20 win rate;
- median T+20 total return;
- SPY-relative performance.

## Current operating decision

**ENGINEERING RESEARCH PHASE: CLOSED — PR #33 merged**

**OPERATIONS: MONITOR — scanner startup recovery accepted; first unattended evidence synchronization pending.**

**NEXT ENGINEERING PHASE: [three separate automation milestones](docs/DQP_AUTOMATION_REQUIREMENTS_2026-12-11.md).** Founder requested retrospective performance tracking, full-universe technical coverage investigation and a separately qualified exceptional non-dividend research lane. No trading authority or changes to existing dividend thresholds.

**UNIVERSE: entire dynamic S&P 500 (founder approved November 30); full US-market expansion deferred.** No fixed watchlist. The 42 historical records are evaluation evidence, not the scanner universe.

**RESEARCH INFRASTRUCTURE: READY; STRATEGY: UNPROVEN/HOLD**

No production or strategy changes justified by the completed study. See [engineering closeout and targeted EA/VZ reconciliation](docs/DQP_ENGINEERING_CLOSEOUT_2026-11-30.md).

Do not change:

- RSI threshold;
- MA200 logic;
- yield/ex-date rules;
- deduplication;
- Telegram retry behavior;
- history persistence semantics;
- ledger/schema work.

## Next high-value task

2026-11-30 founder-approved research direction: see [QuantisNow financial investigator decision and workflow](docs/DECISION_2026-11-30_QUANTISNOW_RESEARCH_PILOT.md). Qualification closed after five reported calls (partial pass); selective research approved, maximum 10 calls per month and two per stock investigation, free only. SEC originals govern facts. No repeat qualification or unattended production integration. Historical runtime snapshot above has not been refreshed.

PR #31 and PR #32 merged and verified. The [offline swing-trade lifecycle evaluation](docs/DQP_SWING_LIFECYCLE_2026-11-30.md) completed seven exploratory scenarios, 41/41 focused tests, 294 independently checked rows. No tested stop combination was positive on mean net returns. The [closeout](docs/DQP_ENGINEERING_CLOSEOUT_2026-11-30.md) resolves EA archival coverage (conditional supplemental outcome only) and corroborates VZ's prior-close discrepancy (exclusion retained). Original 36-signal results frozen; four pending at November 27 cutoff. Conclusions unchanged. QuantisNow direct API HOLD (HTTP 403); no repeat qualification.

Next single action: reconcile the existing evaluator's deployment interfaces and prepare an isolated offline integration candidate, with live activation gated on first unattended evidence synchronization acceptance. December 1–10 audit: seven successful scheduled runs and one network preflight failure (December 9); December 10 recovery succeeded. Technical coverage fell from 120 to 71 of 503. See [automation requirements](docs/DQP_AUTOMATION_REQUIREMENTS_2026-12-11.md). Preserve accepted historical research and incident evidence. No repeat full-cohort retrieval, strategy threshold change, or live monitoring activation without release gates.

Track prospective/current cases normally, including APD, ITW and INVH.

Keep the Sep 10 ITW failed-delivery occurrence as a separate operational incident in audit history.

## Starting a new chat

A new DQP chat should:

1. read this file first;
2. inspect current GitHub `main`;
3. inspect current Termux runtime evidence before changing anything;
4. preserve the historical **27-signal** baseline and the separately verified **42-record** November 30 snapshot;
5. preserve the distinction between Sep 10 failed ITW delivery and Sep 15 successful ITW delivery;
6. avoid strategy changes until the performance study provides evidence.

Never assume a GitHub implementation is deployed until runtime proves it.
