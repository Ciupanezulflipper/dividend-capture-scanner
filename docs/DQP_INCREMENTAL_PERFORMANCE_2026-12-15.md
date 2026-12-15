# DQP — Incremental performance evidence, 2026-12-15

## Scope and disposition

Founder authorized one free market-data batch for MPC, VLO, PSX, CVX and SPY, November 30–December 9 inclusive, and publication of the resulting evidence. Evaluation cutoff: 2026-12-09; inventory snapshot through December 14. This is a documentation-only extension of the frozen [November 27 evaluation](DQP_PERFORMANCE_EVALUATION_2026-11-30.md), not a new strategy, a portfolio backtest, a deployment or live trading authorization. Strategy remains UNPROVEN/HOLD.

The private runtime archive's [history snapshot](https://github.com/Ciupanezulflipper/dqp-runtime-evidence/blob/runtime-evidence/history/6bae888743507b724662f4b5a080afa82d1278839beeaf5b42240201d942a3cf.json) was reconciled with the local P1 replay. It contains 46 records (36 previous usable mature, two preserved exclusions, four November signals newly matured, and four new December signals still immature). KDP reported on December 15 is outside this frozen archive snapshot. The December 11 export acceptance and scheduler-attribution limitation are separate operational matters.

## Results

Four newly matured records passed the existing evaluator's T+20 completion and data-quality checks.

| Symbol | T+20 date | Price return % | Cash-dividend-adjusted return % | Paired total excess vs SPY (pp) | Worst alert-relative close move % | +3% / +5% close targets |
|---|---|---:|---:|---:|---:|---|
| CVX | 2026-12-09 | +1.4838 | +2.3344 | +5.6908 | -1.6176 | hit / hit |
| VLO | 2026-12-03 | -3.5188 | -3.1944 | +0.4088 | -12.6732 | not reached / not reached |
| PSX | 2026-12-07 | +1.6953 | +2.2360 | +4.1604 | -4.0247 | hit / hit |
| MPC | 2026-12-03 | -6.9299 | -6.6575 | -3.0543 | -14.2387 | not reached / not reached |

| Metric | Frozen original cohort | Extended cohort |
|---|---:|---:|
| Usable mature | 36 | 40 |
| Positive price return | 15/36 | 17/40 (42.50%) |
| Positive total return | 19/36 (52.78%) | 21/40 (52.50%) |
| +3% close target | 17/36 (47.22%) | 19/40 (47.50%) |
| +5% close target | 13/36 (36.11%) | 15/40 (37.50%) |
| Median price return | -0.4618% | -0.46185% |
| Median total return | +0.2278% | +0.2278% |
| Beat SPY on total return | 17/36 | 20/40 (50.00%) |
| Median paired total excess | -0.3573 pp | +0.1250 pp |

Pending: MDT, APD, CINF, MDLZ. No post-alert prices requested for these four; no final score assigned. EA remains conditional supplemental only, and VZ remains excluded under the [engineering closeout](DQP_ENGINEERING_CLOSEOUT_2026-11-30.md). The 36 accepted results and two exclusions were preserved field-for-field. Returns use recorded alert prices, daily closes and cash dividends with the earlier approximate same-date SPY entry convention; no actual brokerage fills, fees, taxes, slippage or portfolio weighting. Single-source prices are not independent vendor confirmation. The small median return and 50% benchmark outperformance do not establish a repeatable advantage.

## Execution evidence

- Existing Windows P1 integration workspace: `.runtime/p1-integration-20261211/`; local tracker `tools/dqp_incremental_tracker.py` SHA-256 `0c98f59ea63c570068ecb505a57f8a23d8f5dfe16e043113045e645f06db0d99`. Its prior offline replay receipt reported PASS for 43 records, with no downloads. No claim that P1 is merged or deployed.
- Verified original cache, saved calendar, prior replay state, tracker and exact private history export checksums before retrieval. Reused the complete original OHLC/actions cache through November 27.
- One invocation of the existing evaluator's Yahoo Finance/yfinance batch helper, five approved symbols, November 30–December 9 inclusive. The rectangular request can contain up to 40 symbol/session observations although only 30 were required to close the four windows. No explicit retry or separate dividend request; library may make multiple underlying HTTP requests. No paid service, QuantisNow, scanner execution, Termux changes, threshold changes or repeat historical download.
- Appended the eight exchange weekdays November 30–December 9 to the previously verified calendar; no exchange holiday in that interval. Saved a new local ignored output directory without replacing earlier evidence.
- Existing P1 adapter advanced the four eligible records to FROZEN; four later December records remain ACTIVE; EA/VZ remain EXCLUDED. Four T+20 READY events are research state only, not Telegram deliveries.
- Independent targeted offline arithmetic checked each new 20-session endpoint, complete required close/dividend/split coverage, zero in-window splits, cash-dividend total return and matched SPY return/excess. Five new saved-file hashes rechecked; all passed. No full cohort replay or full test suite rerun.

Local output under `.runtime/p1-integration-20261211/.runtime/p1-extension-20261215/`:

| File | SHA-256 |
|---|---|
| archive.json | `fa20ca1965aa056cb6355006330a2e7649268221eea1a20ca02620b059ff800d` |
| incremental_market_data.csv | `77d46eaacff54dd1400378cd567725c4e84ebb415a2e244e65ba1e825271a07a` |
| combined_market_data.csv | `3cbd5f2a482014c41ab06dacad5c25e30476bd49343f54ffefbd5df0dfa71336` |
| calendar.json | `f77fd12157c0ecb30b4f80ae3fe71bfc4a7e709bfe77fb659cdca20ec6b46af0` |
| state.json | `dab33810ec0f492cfcc59682d1c515af2de2e7c83df9437ef47fec95c46658c0` |

Original market cache SHA-256: `d17cf65afc156e0ba4fc732adaa0c0f1b90194a54ce201fda8132d3698e1f92d`. Local `extension_receipt.json` retains derived metrics, input hashes, four result records and scope. Raw vendor bars, private signal history and private tracker state remain local/private per existing project policy; this public engineering record contains derived results and provenance only.

## Next action

Founder review and merge of this documentation-only record. Reconcile the accepted checkpoint into the project continuity and Obsidian mirror at the next authorized documentation checkpoint. Do not fetch further market data or launch additional implementation solely to update the four immature cases. Preserve the existing P1 integration workstream and separately verify its deployment/readiness before claiming automatic profitability reporting.
