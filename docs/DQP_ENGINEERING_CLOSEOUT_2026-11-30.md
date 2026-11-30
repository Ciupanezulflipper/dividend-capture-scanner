# DQP — Engineering phase closeout and targeted evidence reconciliation

Date: 2026-11-30. Founder-authorized scope: EA/VZ only, documentation reconciliation, close research engineering phase. No production changes, repeat full evaluation, new tools, or paid requests.

## Accepted baseline

PR #31 (performance evaluator) merged at c2d714b2e7a66b93a6e2f4b70d3b1087fa0c79f5; PR #32 (offline swing lifecycle) merged at 8f684f7a7b0b5f62e85c93e3abd60e3d4e172c06. The November 30 phone export contains 42 unique stored records, primary and last-good byte-identical, all 27 original symbols present, 15 additional symbols. Latest stored alert 2026-11-10; runtime scan/Telegram health since then not established. SHA-256 of original history: 17d03910a9eadacc6818832cddfa8ea774a3c11f4753c14d1be543cd94f7163a. Keep the 27-record historical and 42-record current snapshots immutable.

The original evaluation as of 2026-11-27 remains frozen: 36 usable mature, 4 pending (MPC, VLO, PSX, CVX), 2 exclusions (EA, VZ). PR #32 evaluated seven scenarios and independently checked 294 rows; 41/41 focused tests passed. No full repository regression run. See [performance evaluation](DQP_PERFORMANCE_EVALUATION_2026-11-30.md) and [swing lifecycle](DQP_SWING_LIFECYCLE_2026-11-30.md).

## EA — archived coverage recovered, entry provenance unverified

- Stored alert 2026-05-07 14:07:55 UTC; frozen price $200.7899932861328; ex-date 2026-05-27. The cached Yahoo series retained only the August 4 close. Nasdaq confirms the merger closed August 4 and EA ceased trading. The announced $210 cash acquisition was already public on 2025-09-29, before this alert; this is a special-situation/merger-arbitrage candidate, not evidence that the standard pullback thesis worked.
- ChartExchange archived OHLC covers the alert day and all 20 following exchange sessions. Stock Analysis corroborates the late-window observations and June 5 endpoint; its data is split-adjusted, not proof of an original execution. May 7 range $200.25–$201.27; stored $200.79 is inside that range but also exactly matches May 6 close to cents. Intraday execution/freshness cannot be certified. No original provider snapshot or quote timestamp recovered. Treat results as conditional on frozen price, not verified fills. Missing stored dividend yield preserved.
- SEC issuer filing confirms $0.19 dividend payable June 17, record May 27; dividend history confirms ex-date May 27. No evidence of a split affecting this window; no independent corporate-action feed obtained. June 5 T+20 close $203.00, highest observed post-anchor daily high $203.90, lowest $199.45. Neither +3% ($206.8137) nor +5% ($210.8295) reached; neither -3% nor -5% stop touched. All seven modeled scenarios therefore time-exit June 5.
- Single-record calculation using archived closes, confirmed dividend, and the saved SPY series: T+1 -0.1743%, T+3 -0.2988%, T+5 -0.0050%, T+10 +0.5379%, T+20 +1.1007%; alert-relative close drawdown -0.3038%; total return +1.1953%, net +0.9953% assuming 0.20% round-trip costs. Same-date gross SPY total +0.8160%, gross excess +0.3792 pp.
- Disposition: archived price coverage resolved; conditional supplemental result only, not a rewrite of the 36-record published result. No automatic exclusion of future acquisition candidates or threshold change authorized.

Sources, retrieved 2026-11-30:
- https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-545
- https://www.ea.com/ea-play/news/ea-announces-agreement-to-be-acquired
- https://chartexchange.com/symbol/nasdaq-ea/historical/
- https://stockanalysis.com/stocks/ea/history/
- https://www.sec.gov/Archives/edgar/data/712515/000071251526000053/ea-20260501.htm
- https://stockanalysis.com/stocks/ea/dividend/

## VZ — discrepancy corroborated; exclusion retained

- Stored alert 2026-09-24 14:25:19 UTC; frozen $46.52000045776367. Saved Yahoo September 23 close $46.52; September 24 OHLC $46.92/$47.77/$46.92/$47.32 (rounded). Stock Analysis and ChartExchange corroborate both sessions. The frozen price is below the full regular-session range and matches the prior close exactly to cents.
- In the last verified runtime implementation 140f1b7905dcc8dadfaf190c03c1d7dc24470799, dividend_scanner.py lines 892–904 request ticker_obj.history(..., auto_adjust=True) and use the last non-null Close, without establishing that it is the current session's quote at this selection point. A stale previous-close bar is a strong explanation, not a proven historical fetch result. Adjustment basis and original provider timestamp remain unknown. EA's matching prior close reinforces the need to distinguish alert timestamp from price observation timestamp.
- Disposition: keep VZ as DATA_QUALITY_EXCLUDED; do not substitute the opening price, close, adjusted close or guessed intraday price. Its historical outcome remains unknown at the intended entry. No retroactive data mutation. Review price-date freshness only if new naturally occurring runtime evidence warrants it; no scanner repair in this closeout.

Sources:
- https://stockanalysis.com/stocks/vz/history/
- https://chartexchange.com/symbol/nyse-vz/historical/
- https://github.com/Ciupanezulflipper/dividend-capture-scanner/blob/140f1b7905dcc8dadfaf190c03c1d7dc24470799/dividend_scanner.py#L892-L904

## Supplemental arithmetic sensitivity, not a replacement backtest

Append the one conditional EA outcome to existing 36-result aggregates only. Do not repeat the full study. 42 stored = 36 original usable + 1 conditional EA + 1 excluded VZ + 4 immature. If EA is included, 37 evaluated; +3% close hits 17/37 (45.95%), +5% 13/37 (35.14%), positive price 16/37 (43.24%), positive total 20/37 (54.05%); median total +0.2601%, median paired total excess -0.1588 pp. Seven scenario arithmetic mean net returns (including EA conditional): hold20 +1.5865%, target3 -0.0655%, target5 +0.3547%, target3/stop3 -0.4081%, target3/stop5 -0.8189%, target5/stop3 -0.2792%, target5/stop5 -0.7478%. Conclusions unchanged. No claim of live profitability, no selection of best in-sample rule.

Verification: existing history and raw market-data hashes matched before the targeted calculation; source report and lifecycle report retained. No full-cohort rerun, no new market-data batch, no new tests or source code changes. Web historical archive lookup only; no QuantisNow or paid requests.

## Closure decision and next evidence

Engineering phase CLOSED upon founder merge of the documentation reconciliation. Research infrastructure READY for offline analysis; strategy UNPROVEN/HOLD; production MONITOR (current runtime health not verified); live trading and live target monitoring not authorized. Do not repeat provider qualification, full-cohort evaluation, threshold grid searches or rebuild tools. QuantisNow direct API remains HOLD after repeated HTTP 403 responses; manual selective Cursor MCP only within approved free limits.

Next operational evidence: confirm a naturally occurring scan/heartbeat and, if a new signal appears, verify price observation date/time versus alert time. The last stored signal November 10 does not prove a scanner failure. Do not trigger a scan or add scheduling solely to close this phase. Allow the four pending 20-session windows to complete and evaluate new evidence under frozen rules. Do not start another engineering phase without a demonstrated defect or founder-authorized need.

Obsidian is a mirror of this canonical GitHub decision. Keep the local evidence directories ignored and untouched. No raw history or licensed vendor bars committed.
