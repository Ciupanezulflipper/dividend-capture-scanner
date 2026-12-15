# DQP — Five additional shadow-research improvements (2026-12-15)

## Authority and scope

Founder approved implementation of all five recommendations: source freshness, full-universe technical coverage investigation, independent price-risk scoring, factor effectiveness tracking and a separate exceptional non-dividend lane. This candidate implements the offline research logic and verified-input interfaces. It does NOT claim completed 503-company technical coverage, source verification, automatic integration or trading readiness.

PR #39 shadow opportunity score v1 merged at 2026-12-15T17:38:14Z (b73d078d51143935b56ba7e48a0a05155fb6492b). Preserve its rules and prospective boundary. Register this additional research policy at its own actual founder-approved merge timestamp; never backdate. Policy ID dqp-shadow-research-v1, canonical SHA-256 f7a92675904ad1b8c068b5c703404df8bac276b807cd5e34704e305b722fb8a7. All retrospective calibration is in-sample, not independent validation.

P1: founder-reported Samsung offline installation and exporter acceptance passed with 47 records (40 FROZEN, 5 ACTIVE, 2 EXCLUDED); cron activation reported PASS at 08:30 NY weekdays, preserving 10:00 scanner and 13:30 exporter. Exporter replacement SHA-256 946eed8d268507b4373ec2999f426283e0f91ee8535462ec361b13312ce5b826, old rollback SHA-256 301211478565645c0464596c2315d87faadd58d34bb74688a48f45837f3af309. Natural unattended acceptance and remote manifest verification still pending. No P1 code, launcher, cron, exporter, scanner, Telegram or history change in this PR. No new market-data requests, paid resources, order execution or production threshold changes.

## 1–2. Freshness and coverage

Input: exact saved scanner CSV and checksum; verified exchange calendar; optional verified symbol-specific evidence snapshots and shared raw-price cache. CLI reads only local inputs and prints private research JSON. It never authenticates an issuer or independently checks a source merely because a URL is supplied. Upstream verification of real official-source records and cache observation receipts remains required.

Price quality: UNKNOWN without observation session, source and observation timestamp; INVALID for future/invalid observation or symbol/basis; STALE for an older completed session; FRESH for the expected prior completed session with valid inputs observed after 16:00 ET and before the snapshot. Conservative close-time rule also applies on early-close days. Separate supplied technical snapshots from original scanner values; matches_report identifies equality, not proof of original freshness. No treating scan date as price date.

Dividend quality: separate past, unknown, forward within/outside reference window, issuer verified, issuer disagreement and missing report date. Missing date never means nonpayer. Explicit nonpayer confirmation requires current upstream verified issuer evidence, with conflicting forward dates classified as mismatch. Reference RSI <38 and dividend window 21 calendar days match source defaults, not independently established runtime environment overrides. Preserve original reason separately.

Coverage: reconcile unique observed universe, existing usable price/MA200/RSI, verified fresh technical data, reference technical pass, suppression at dividend gate, missing/unverified and reasons. Derive shadow SMA200 and Wilder EWM RSI14 from 200 complete prior-session split-free raw closes with symbol-specific cache SHA/source/observation-time provenance. This shadow RSI basis may differ from production pandas-ta or adjusted-price history; no claim of equivalence. Risk can use 21 closes if 200 unavailable. Shared-cache reuse and rotating missing-symbol plan capped at 25 symbols per proposed batch; plan only, no retrieval executed. Never rerun scanner or request all 503 independently. Live provider integration, resource budget and actual coverage acceptance remain pending.

Verified December 14 evidence: [private daily manifest](https://github.com/Ciupanezulflipper/dqp-runtime-evidence/blob/runtime-evidence/days/2026-12-14/manifest.json), report SHA-256 8ce8c74a1bfac7b19cc4d688c865b7856790e0d1432c4df2ec7a001c80ed1d04; run completed 15:18:18.155064 UTC. 503 unique rows; 83 (16.5%) complete technical inputs; six pass reference RSI/MA rule; 420 skipped before technicals (287 past dates, 50 outside window, 83 no date). Zero verified price freshness observations because archived report lacks observation timestamps; not evidence that prices were stale. All 503 require missing or unverified technical provenance reconciliation. The original source obtains price history only after dividend-date gate. Actual independent full-universe technical coverage is NOT yet established.

## 3. Price-risk score

Separate 0–100 proxy, higher means more measured historical price risk. Use 21 complete sessions strictly prior to alert (20 daily log returns); reject missing closes/splits or nonzero splits. Volatility: annualized sample standard deviation below 20% = 0, 20–<35% = 30, >=35% = 60. Prior peak-to-trough drawdown magnitude below 5% = 0, 5–<10% = 20, >=10% = 40. Bands 0–29 LOW, 30–69 ELEVATED, 70–100 HIGH. Unknown is not low risk. Fixed provisional heuristic; not complete fundamental, liquidity or portfolio risk. For historical state, retrospective pre-alert bars may have been retrieved later; no proof of contemporaneous score. Scan-side use requires verified observation receipt tied to exact cache hash and pre-snapshot timestamp. No post-alert bars used as inputs.

40 mature: LOW 14, ELEVATED 5, HIGH 10, UNKNOWN 11. Worst realized T+20 close drawdown by band: -9.6206%, -8.2371%, -14.2387%, -8.8358% respectively. Medians do not establish reliable separation. Score and opportunity are independent; report both, cohort results and data coverage, no automatic suppression.

## 4. Factor effectiveness

Leave-one-factor-out shadow comparison: remove exactly one factor and normalize remaining points to 100; use identical >=70 selection cutoff and common complete-input cohort. Keep unknown-score records separate. Report selection counts, additions/removals, missed positive signals, total/net returns (assumed 0.20% cost), SPY, drawdown and close-target outcomes. Do not select or remove rules on retrospective performance alone; preserve separate prospective cohort starting at actual research registration.

| Scenario | Mature selected | Positive total | Median net % | Change pp | Missed positive (known cohort) |
|---|---:|---:|---:|---:|---:|
| Full score | 20 | 13 | +0.7800 | — | 6 |
| Without timing | 21 | 11 | +0.2720 | -0.5080 | 8 |
| Without MA200 distance | 22 | 14 | +0.7800 | 0 | 5 |
| Without RSI | 19 | 12 | +0.2720 | -0.5080 | 7 |
| Without yield | 22 | 14 | +0.7800 | 0 | 5 |

Common complete-input mature cohort 38; two mature UNKNOWN both positive are retained outside comparison. Correlated factors, unequal selection counts and in-sample design prevent causal conclusions. No actual trades or brokerage charges.

## 5. Separate non-dividend lane

Proposed explicit eligibility contract for founder review/merge, not automatic activation. Separate strategy ID dqp-exceptional-nondividend-v1; all gates must pass: verified current index membership; issuer-confirmed nonpayer (not missing date); verified fresh technical snapshot, price >=5% above MA200, 35<=RSI<38; verified cache-based price-risk <=40; positive TTM free cash flow and operating income with USD financial period <=150 days old, publication and verification before snapshot, verification <=30 days; average 20-day dollar volume >=USD20m, observation on prior completed session; earnings at least 8 calendar days away; verified no material adverse catalyst. Membership/issuer/events evidence <=7 days old; provenance references and actual source verification required upstream. Missing or contradictory inputs yield UNKNOWN or NOT_ELIGIBLE; no alerts/trades. Source evidence acquisition and separate outcome tracking for hypothetical non-dividend entries remain unimplemented; do not insert them into delivered dividend history or mix denominators. In actual December 14 archive all 503 UNKNOWN, zero qualified, because source proof missing. No assertion no non-dividend opportunities exist.

## Validation and provenance

13 focused tests PASS, exit 0. Initial eight tests failed on absent implementation; after first implementation ten passed; three subsequent boundary tests failed as expected (reference window, cache provenance handoff, risk cohort reporting) and final all 13 passed. Final offline real state and real 503-row archived scan acceptance passed; input hashes verified before and after. No previous P1 suite repeated.

Local private outputs under .runtime/p1-integration-20261211/.runtime/p1-extension-20261215/:
- shadow-research-state-calibration-final.json SHA-256 1927030c2fe968fc3f52603af15ede0ca33a6d7617ab7b71de0866c5aecc675c
- shadow-research-coverage-20261214-final.json SHA-256 5365fd20e8de8d5d8c1096b8d60e0adcfb00feb3b27c07f9da075a447208b549
- state.json SHA-256 dab33810ec0f492cfcc59682d1c515af2de2e7c83df9437ef47fec95c46658c0 (46 records, 40 mature)
- combined_market_data.csv SHA-256 3cbd5f2a482014c41ab06dacad5c25e30476bd49343f54ffefbd5df0dfa71336
- research-calendar-verified-package.json SHA-256 0915c8e13aeb61bb2f8f0a2d81f9d2b853844cc7994bac499f9aa95ed0d69be2, exact previously installed calendar bytes.
- Archived scanner CSV as above. Private scores, bars and history remain local. Provisional future boundary only used for retrospective calibration.

## Remaining operational gates

1. Founder merge registers research policy and proposed P3 criteria.
2. First unattended P1 acceptance using private GitHub evidence, preserve current running release and schedule.
3. Connect existing private report consumer to shadow score and research outputs using verified existing P1 evidence. No second uploader. Automatic reports and source observation recording not implemented or activated by this PR.
4. Establish minimal bounded shared provider cache-fill pilot and verify source provenance (including actual issuer/index/financial records). Record concrete runtime/request/storage budget and get required approval before new data requests. No paid service.
5. Separate P3 prospective registration/outcome tracking and verified data; no production alert activation until founder approval. Prospective comparison must mature and include risk/missed winners/coverage. Do not retrospectively tune.
6. Reconcile GitHub continuity and Obsidian at accepted deployment closeout. Strategy UNPROVEN/HOLD. No production changes.
