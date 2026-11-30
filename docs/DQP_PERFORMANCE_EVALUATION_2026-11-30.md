# DQP — Delivered-signal performance evaluation, November 30, 2026

Status: 42 tracked records reconciled; 36 completed evaluations independently recalculated; 4 pending; 2 mature data-quality exclusions. Strategy HOLD; no production change.

## Evidence and methodology

- Phone export dated 2026-11-30; original history and last-good copies are byte-identical. SHA-256: `17d03910a9eadacc6818832cddfa8ea774a3c11f4753c14d1be543cd94f7163a`. Existing 27 symbols remain present; 15 additional symbols; 42 unique symbols. Earliest alert 2026-05-07, latest 2026-11-10. This verifies stored history, not every Telegram delivery or runtime health since November 10. The failed September 10 ITW occurrence remains excluded; only the September 14 delivered record is present.
- Cutoff: 2026-11-27, last completed US trading session as of the evaluation. Explicit NYSE calendar generated for 2026-04-30 through 2026-11-27, with May 25, June 19, July 3, September 7 and November 26 excluded. Source: https://www.nyse.com/trade/hours-calendars. November 27 was an early close and remains a session.
- One Yahoo Finance/yfinance batch invocation, 42 symbols plus SPY, with actions=True and auto_adjust=False; no separate dividend downloads or explicit retries. The library may make multiple underlying requests. Saved raw bar evidence covers 2026-04-30 through 2026-11-27, 147 dates, 43 symbols. No vendor-paid data or QuantisNow calls. Yahoo is a single source, not independent market-data confirmation.
- Frozen recorded alert price is the stock return denominator. T+1/T+3/T+5/T+10/T+20 use exact completed sessions after the anchor (US Eastern alert date or preceding session for non-session alert); +3%/+5% use daily closes, not intraday highs. PSA's Labor Day alert is flagged. Same-day alert price versus daily SPY close is an approximate benchmark entry convention, not a simultaneous executable intraday fill. Drawdown means worst close-based adverse movement relative to alert price, floored at zero, not peak-to-trough drawdown or intraday maximum loss.
- Dividend-adjusted returns add recorded cash distributions on ex-dates within the holding window; SPY price and dividend-adjusted comparisons use identical anchor and exit dates. No commissions, spread, taxes, slippage, reinvestment or portfolio position-sizing assumptions. Corporate-action and alert-range checks conservatively exclude unverified prices. Missing dividend yield for EA/JNJ/ED is flagged, not imputed. No changes to history or production strategy.

## Results

| Metric | Value |
|---|---:|
| Total stored signals | 42 |
| Calendar-eligible T+20 | 38 |
| Usable mature signals | 36 |
| Pending | 4 |
| Mature data-quality exclusions | 2 |
| +3% close target | 17/36 (47.22%) |
| +5% close target | 13/36 (36.11%) |
| Positive T+20 price return | 15/36 (41.67%) |
| Positive T+20 total return | 19/36 (52.78%) |
| Median days to +3% / +5%, hits only | 4 / 7 |
| Median / worst alert-relative close drawdown | -4.2255% / -9.7450% |
| Median T+20 price return | -0.4618% |
| Median T+20 cash-dividend-adjusted return | +0.2278% |
| Median SPY price return | +0.1491% |
| Median paired price excess | -0.7914 pp |
| Median paired total-return excess | -0.3573 pp |
| Beat SPY on total return | 17/36 |
| Dividend-adjusted and benchmark coverage | 36/36 usable |

| Cohort | Usable | +3% | +5% | Positive price | Median total return | Median total excess vs SPY |
|---|---:|---:|---:|---:|---:|---:|
| Original 27 symbols | 26 | 15 | 12 | 12 | +0.3079% | +1.1273 pp |
| Additional 15 symbols | 10 | 2 | 1 | 3 | -1.9622% | -3.5732 pp |
| First 19 chronological alerts | 18 | 13 | 12 | 12 | +6.3277% | +7.3244 pp |

The first-19 subset is not exactly comparable to the prior reported September 19-signal study; EA lacks an adequate current Yahoo history and one source/method change affects comparability. Do not treat this as proof of deterioration on identical matched inputs. It does support weaker outcomes among the additional symbols in the present evaluation. No demonstrated consistent investment edge, no justified threshold change, and no live-trading authorization. Small correlated sample and costs matter.

Excluded: EA (missing alert-session price/range and insufficient Yahoo bars); VZ (recorded alert price 46.52 below Yahoo day range 46.92–47.77; price basis unverified). Do not silently drop either from the 42-record inventory. Pending completed post-alert sessions as of cutoff: MPC 16, VLO 16, PSX 14, CVX 12. Do not count early hits in mature hit-rate denominators.

## Implementation and verification

- Existing untracked evaluator and 18 original tests were preserved in the Windows checkout. Work performed in an ignored isolated review directory. Seven new regressions first failed against the original and passed against the full corrected replacement; 18 existing + 7 regressions + 5 calendar/provider tests = 30 passed. Additional safeguards: conflicting dividend values, missing yield, missing-session continuity, split/alert-range checks, single batch, same-date total-return benchmark. The five additional calendar/provider tests were written after implementation; do not describe them as red-green TDD.
- Independent calculation from saved raw bars checked all 36 usable records, including T+1/3/5/10/20, target dates, drawdown, cash distributions and matching SPY dates. It verified all 42 record identities, frozen prices and original history hash. No full repository regression run, production execution, or second market-data retrieval. Local history_store.py normalized Git blob matches GitHub main: `cf6e883ce171a44ad229f50f30794c3e6603cf2c`.
- Local evidence directory: `.runtime/evidence/2026-11-30-dqp-history-Jj8g6X/`. Isolated review: `.runtime/evaluator-review-20261130/`. Report subdirectory: `report-2026-11-27/`. Files retained locally only (no raw history or raw vendor bars committed):
  - `dqp_performance_summary.json`: SHA-256 `c7adaa80cad6718035840db3b50a0743a49aef25e837602afbfba353baf1e04d`
  - `dqp_signal_performance.csv`: SHA-256 `e121cd34c98282f4f333ee7b9b3f8e9a49f9c2c4ca2ce0185b5364bccc3dceb0`
  - `market_data_raw.csv`: SHA-256 `d17cf65afc156e0ba4fc732adaa0c0f1b90194a54ce201fda8132d3698e1f92d`
  - Session calendar in review root: `nyse_sessions_2026-04-30_to_2026-11-27.json`.
- Offline command: `python -B -m unittest discover -s tests -p "test_dqp_*.py" -v`. Live evaluator requires explicit prior completed session cutoff and verified session calendar; raw evidence already exists, so do not rerun the download. The existing tracked `tools/audit_signal_performance.py` is separate and unchanged.

## Next action

Review the two excluded data cases using existing evidence first; if needed, a bounded independent price-source check only for EA/VZ. Do not repeat all 42 market requests. Wait for the four remaining T+20 windows to mature naturally before extending the cohort. Preserve the frozen original 27 and current 42 record evidence; do not modify thresholds or production based on this study. QuantisNow unattended access remains HOLD (repeated HTTP 403; actual free quota policy conflicts with earlier documentation); retain manual Cursor MCP research only if useful. No further direct API troubleshooting.

