# DQP — Offline swing-trade lifecycle evaluation

Date: 2026-11-30. Cutoff: 2026-11-27, last completed US session in the existing evidence.

## Scope and implementation

Companion to [the November performance evaluation](DQP_PERFORMANCE_EVALUATION_2026-11-30.md), merged in PR #31. The existing evaluator and production scanner are unchanged. `tools/dqp_swing_lifecycle.py` consumes the frozen history, saved raw OHLC/dividends/splits, previous evaluation CSV, and saved exchange calendar. It makes no market-data calls, places no orders, and writes only a new local report directory. Its 294 rows represent 42 stored signals replayed under seven fixed, exploratory exit policies, not 294 separate historical investments. All scenarios use the same 36 usable mature signals in aggregate; four immature signals are separately tracked even where a hypothetical exit has occurred, and two data-quality exclusions (EA/VZ) are preserved.

### Assumptions

- Hypothetical long entry at frozen signal price. Exit orders active from T+1, never on the alert date (the intraday alert-time path is unavailable). Maximum 20 completed exchange sessions. No target reached: close on T+20. A daily high reaching the target models a limit fill at that price, including favorable opening gaps (no extra gain credited). Thresholds use unrounded mathematical prices; actual ticks, order fills, spreads, liquidity, and execution are not verified.
- Stop-loss percentages are measured from entry. A daily low crossing the stop models a fill at the stop, but an opening gap through it fills at the worse open. If the open is between target and stop and both are touched during a session, stop-first is used and the ambiguity is flagged; opening prints beyond either level take precedence. No exact intraday touch time inferred. Observed exit-session OHLC is recorded alongside the modeled exit price, not misrepresented as a fill.
- Cash dividends on post-anchor ex-dates through exit day inclusive; no reinvestment. Missing dividends leave net P&L unknown. Missing or invalid OHLC, missing split evidence, or split during an active holding window blocks the evaluation. Prior exclusions and flags are inherited. Session anchor convention and price-basis caveats from PR #31 remain.
- Illustrative round-trip cost of 0.20% of initial notional; net P&L per $1,000 is a normalized hypothetical outcome, not account P&L. No actual fees, taxes, financing or position-sizing constraints measured. SPY comparison uses anchor and exit session closing prices plus distributions, no benchmark costs, approximate for intraday entries/exits. This is not a compounded, capital-constrained portfolio backtest.
- Seven scenarios fixed before replay: time exit; +3% and +5% targets without stops; +3% and +5% targets crossed with -3% and -5% stops. These are exploratory research choices, not live strategy thresholds or recommendations.

## Verified results

36 mature usable trades per scenario, all with net and benchmark coverage.

| Target | Stop | Target exits | Stop exits | Time exits | Net wins | Mean gross total | Mean net total | Avg sessions | Profit factor |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| None | None | 0 | 0 | 36 | 18 | +1.8029% | +1.6029% | 20.00 | 1.8618 |
| +3% | None | 18 | 0 | 18 | 22 | +0.1051% | -0.0949% | 12.14 | 0.9392 |
| +5% | None | 13 | 0 | 23 | 19 | +0.5369% | +0.3369% | 15.39 | 1.1913 |
| +3% | -3% | 16 | 20 | 0 | 16 | -0.2471% | -0.4471% | 4.61 | 0.7371 |
| +3% | -5% | 17 | 16 | 3 | 18 | -0.6693% | -0.8693% | 7.06 | 0.6052 |
| +5% | -3% | 11 | 24 | 1 | 12 | -0.1146% | -0.3146% | 6.53 | 0.8412 |
| +5% | -5% | 12 | 19 | 5 | 14 | -0.5962% | -0.7962% | 9.44 | 0.6935 |

The time-exit baseline reproduces the previous gross arithmetic mean of +1.8029%; median net return is only +0.0278%, with a worst net trade of -7.6158%. +5% without stop has a small positive mean net return but mean net excess versus same-window gross SPY is -0.0904 pp. All tested stop combinations have negative mean net returns. Stops limited worst observed individual losses but do not guarantee loss limits; adverse gaps occurred (e.g. MRSH -5% stop, modeled net -5.5858%). No ambiguous double-touch exits in this sample; the stop-first rule is tested offline. Results do not justify selecting the best in-sample rule or trading without protection.

Recent immature cohort: +5% no-stop CVX exits Nov 13 at +4.8% illustrative net, PSX exits Nov 11 at +4.8%; MPC and VLO remain open with price mark returns -10.8877% and -10.9456%, respectively, on Nov 27. +3% no-stop MPC additionally touched its target Nov 12, and PSX touched intraday Nov 9 before its daily-close confirmation Nov 11. All four stop-based scenarios have hypothetical exits for all four immature signals. They are not mixed into the mature sample. Two exclusions remain unresolved.

## Verification and evidence

- PR #31 main was verified at `c2d714b2e7a66b93a6e2f4b70d3b1087fa0c79f5`. Prior evaluator blob unchanged: `21be9b7401e4bbeb1b7090f1c152b8b3b191d18f`.
- Eleven new tests failed against an intentionally unimplemented interface and passed after the complete implementation. The full focused offline evaluator/lifecycle suite passed 41/41 (30 prior + 11 new). Independent vectorized price-path reconstruction checked all 294 rows, including 273 hypothetical closed positions across scenarios, first eligible dates, gap/stop/target fills, dividends, net P&L, and SPY matching; all passed. No full repository regression run.
- Input hashes were checked against existing evidence before and after the replay; unchanged. No repeated market-data download, production runtime changes, or QuantisNow requests.
- Local report: `.runtime/swing-review-20261130/report-2026-11-27/`. Files: `dqp_swing_lifecycle.csv` (SHA-256 `a0a6e05406e0b6f022739d97e3d22d7755df38cb506318e5e1b60c63689be45e`); `dqp_swing_summary.json` (SHA-256 `6d44946d3ec798e2947ffefc4a8263041d19049e76af6843b2643fa0c9c5a874`). Inputs remain in the previous local evidence directories. Raw data and history are not committed.
- Offline CLI: `python -B tools/dqp_swing_lifecycle.py --history-path HISTORY --market-data CACHED_OHLC_CSV --evaluation-csv PRIOR_REPORT_CSV --calendar-json SESSION_CALENDAR --as-of 2026-11-27 --out-dir NEW_REPORT_DIRECTORY`. The cost assumption defaults to 0.20%; an explicit sensitivity rerun may use `--cost-pct`, but do not optimize on this sample or download the same data again.

## Decision

Research evaluator extension complete within verified scope, subject to founder review and merge. Strategy HOLD. No live monitoring, execution or new threshold approval. Resolve EA/VZ only with bounded existing/independent evidence, and later extend on naturally matured or new signals using a frozen evaluation policy. No further in-sample grid search justified now.
