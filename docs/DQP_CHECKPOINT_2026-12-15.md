# DQP — Deployment and research checkpoint, 2026-12-15

## Current state and authority

Founder requested consolidation in GitHub and Obsidian. GitHub plus verified runtime/data evidence govern; Obsidian mirrors knowledge, not runtime authority. **OPERATIONS: MONITOR. STRATEGY: UNPROVEN/HOLD.** No trading authority or changes to existing dividend thresholds, deduplication or history semantics. Dynamic S&P 500 remains the approved universe; no full-US expansion.

| Milestone | Status and evidence |
|---|---|
| Startup recovery | Accepted December 1–10; PR #34 merged November 30. Seven of eight weekday scans successful; Dec 9 preflight failed, Dec 10 recovered. |
| P0 private archive | Backfill and December 11 export observed; scheduled-process attribution not conclusively proven by commit alone. Single existing uploader, private archive only. |
| P1 incremental evaluation | PRs #31–33 historical research accepted; #36 adds four matured cases, retaining frozen original 36 and two exclusions. |
| P1 unattended controller | PR #37 merged; #38 Termux publication correction merged. 21 focused controller/release/export/Termux tests passed after correction. |
| P1 device offline acceptance | Founder supplied Termux output: COMPLETE, 47 records = 40 FROZEN + 5 ACTIVE + 2 EXCLUDED, Telegram disabled, no market fetch. Persistent export-ready manifest accepted by exporter. |
| Production exporter | Founder supplied rollback backup PASS, replacement checksum PASS, installed; offline check 116 days, 297 source files, identical history, 4 identical copies, 16 conflicting groups, 1 performance manifest/4 files. |
| P1 schedule | Founder supplied activation PASS; existing scanner and export schedules preserved. Actual first unattended P1 execution and remote evidence verification pending. |
| Opportunity shadow v1 | PR #39 merged; seven focused tests passed, offline calibration complete. Not scheduled or deployed. |
| Five research improvements | PR #40 merged; 13 focused tests passed, actual archived scan and accepted state replay passed. Offline logic only; verified input acquisition and automatic integration pending. |

## Immutable references

- [#34 startup incident](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/34): 7c5bff8409ed31e69e38606f12795f88ed5066ce, merged 2026-11-30T18:07:10Z.
- [#35 requirements](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/35): 05b496123772eda25e1538bf04d5bb14bfb70fd6, merged 2026-12-15T16:16:24Z.
- [#36 incremental results](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/36): 370670f99abbaa239ea272d7c5652407aa3dcfbd, merged 2026-12-15T15:44:42Z.
- [#37 controller](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/37): a6faaeba0e9df6b45d65446fca7ab8f51b931087, merged 2026-12-15T16:16:41Z.
- [#38 Termux fix](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/38): cced87554b10b2cc03311450a478aad05584cf0c, merged 2026-12-15T17:11:00Z.
- [#39 opportunity score](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/39): b73d078d51143935b56ba7e48a0a05155fb6492b, registered 2026-12-15T17:38:14Z.
- [#40 research package](https://github.com/Ciupanezulflipper/dividend-capture-scanner/pull/40): 038c9e0f56b756f8b352e63ad34983db88d66e2c, registered 2026-12-15T17:49:39Z.

Registration times above are actual founder merge times. Do not backdate prospective cohorts or silently retune the policies.

## Runtime boundaries and next acceptance

Last reconciled scanner HEAD 140f1b7905dcc8dadfaf190c03c1d7dc24470799; separate private P1 release release-20261215-r2. Device evidence reported by founder, not independently re-executed for this documentation checkpoint. Android Python lacked os.link; corrected immutable publication uses exclusive per-target lock, fsynced temporary file and atomic replacement. Stale lock fails closed. Preserve the accepted fix.

Existing weekday CRON_TZ=America/New_York schedule: 08:30 P1 evaluation (20-minute timeout), 10:00 scanner, 13:30 existing private exporter. December 16 Bucharest times 15:30, 17:00, 20:30. Existing exporter extended, not duplicated. Replacement SHA-256 946eed8d268507b4373ec2999f426283e0f91ee8535462ec361b13312ce5b826; verified backup 301211478565645c0464596c2315d87faadd58d34bb74688a48f45837f3af309. Fixed release path requires update on future release. Crontab backup confirmed by founder. Do not use legacy cron installer that may remove entries. Calendar input is pinned; exceptional exchange closures require refresh; no new calendar validation performed in this checkpoint.

**Next single action, owner ATLAS:** after natural December 16 export, inspect actual P1 execution, evaluation/delivery state, request bounds, history integrity, private manifest and all referenced artifact hashes. Confirm scheduler attribution with runtime evidence where available, no duplicates, and original scan/export continuity. No forced run, extra download, deployment or repeated historical tests. If evidence incomplete, state UNKNOWN and request only missing proof. Weekly report delivery has not been demonstrated by activation alone. No founder approval needed for read-only acceptance.

## Performance baseline and research

Verified local 46-record snapshot through Dec 14 (40 mature, 4 active, 2 excluded); founder-reported device snapshot 47 (5 active, adding one). Evaluation cutoff Dec 9. These are signal evaluations, not portfolio or realized profits. Do not collapse the two historical snapshots or infer new final outcomes.

40 mature: 21 positive total returns (52.5%), 17 positive price returns, 20 beat SPY, median total +0.2278%, median price -0.46185%, median paired total excess +0.1250 pp, 19 +3% and 15 +5% close hits. Median total after assumed 0.20% cost +0.0278%. No established edge. Preserve EA/VZ exclusions and original frozen results.

Opportunity v1: timing 40, MA200 distance 30, RSI 20, yield 10. Prioritize >=70, standard 50–69, deprioritize <50, unknown missing input. No suppression. Historical calibration: prioritized 20, 13 positive, median total +0.9799%; standard 9, 4 positive, median -0.4631%; deprioritized 9, 2 positive, median -1.9730%; unknown 2, both positive. Prioritized group contains worst drawdown -14.2387%. These are in-sample hypotheses, not validated investment recommendations.

Five improvements approved:
1. Price and issuer-dividend freshness, UNKNOWN without verified observation/source.
2. Full-universe coverage diagnostics, cache-derived technicals and rotating <=25-symbol proposed fill plan. Actual Dec 14 report: 503 unique, 83 complete technical observations, 420 skipped before technicals (287 past, 50 outside window, 83 no date); 0 independently verified fresh price observations because timestamps absent. Not proof of stale quotes.
3. Separate price-risk proxy: volatility 60, pre-alert drawdown 40. 40 mature retrospective scores: 14 low, 5 elevated, 10 high, 11 unknown; not comprehensive risk or proof of contemporaneous availability.
4. Factor ablation with common complete-input cohort and fixed selection threshold: full score median hypothetical net +0.7800%; without timing or RSI +0.2720%; without MA200 distance or yield +0.7800%, admitting two additional mature cases each. No factor removed.
5. Exceptional non-dividend lane, separate ID and denominators; conservative qualification requires verified nonpayer, membership, fresh technicals, risk, fundamentals, liquidity, earnings and adverse-catalyst evidence. Missing dividend date does not mean nonpayer. Dec 14 all 503 UNKNOWN, zero qualified, no conclusion about actual opportunities.

Exact scoring policies, thresholds, hashes and limits are in the [opportunity policy](https://github.com/Ciupanezulflipper/dividend-capture-scanner/blob/main/docs/DQP_SHADOW_SCORE_V1_2026-12-15.md) and [research policy](https://github.com/Ciupanezulflipper/dividend-capture-scanner/blob/main/docs/DQP_SHADOW_RESEARCH_V1_2026-12-15.md). Both approved for shadow research, not live strategy activation.

## Remaining work, sequenced not reduced

After P1 unattended acceptance: integrate automatic shadow reporting using existing verified evidence and a single writer; maintain separate prospective/historical cohorts. Then establish bounded shared cache-fill/source verification pilot with explicit budget and verified receipts, full-universe coverage acceptance, and separate non-dividend prospective outcome tracking. P3 source acquisition and outcome tracking are not implemented. No new paid service; no unbounded per-symbol requests; no production alert changes before separate approval. Respect locked 50–100 resolved-signal review threshold from D43; sample size alone never establishes an edge.

## Lessons and cost

Do not confuse merged, installed, activated, and unattended accepted. Do not confuse clean candidates with delivered signals, report dates with observation timestamps, or missing dividend dates with nonpayers. Distinguish split-free retrospective price risk from actual risk at alert time. Preserve unknowns and frozen records, reuse cache and accepted validation. Do not repeat historical research, exporter installation, prior test suites, or QuantisNow qualification without invalidating evidence. Direct QuantisNow API HOLD.

One previously authorized free incremental five-symbol batch completed; subsequent offline work made no additional market-data requests. No new paid services or incremental subscription cost reported. Actual AI subscription allocation not measured; no claim of zero total operating cost. Public engineering documentation contains aggregate findings only; private raw history, scores, market cache and credentials remain private.
