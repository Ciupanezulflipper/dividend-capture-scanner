# DQP — Dividend shadow score v1 (2026-12-15)

## Scope and registration

Founder authorized implementation of an explainable scoring model in shadow mode. This is a separate, offline, read-only research lane over **delivered** dividend signals, not a change to the original scanner, and not P2 full-universe coverage or P3 non-dividend research. Existing P1 installation, exporter and schedule remain unchanged while first unattended acceptance is pending. No orders, alerts, scanner thresholds, extra market retrieval, subscriptions or second uploader.

The candidate policy is fixed in tools/dqp_shadow_scoring.py, ID dqp-dividend-shadow-v1, canonical policy SHA-256 dd0ab8bcc3a641e2971f5c0c58a0cd890c535a2f2d61f984f25df778756a1480. Proposed heuristic weights are deliberately simple, not fitted probabilities or optimized coefficients. The 40 mature signals used to inform the policy are calibration, never independent validation. Register the prospective boundary using the actual founder-approved policy merge timestamp (UTC, never backdate); retain that timestamp and policy hash for every subsequent report. Do not select or change rules on the prospective cohort without registering a new version and preserving the old one.

## Score contract (100 points)

- Ex-dividend timing: 7–14 calendar days inclusive = 40; other nonnegative whole days = 0.
- Price distance above MA200: at least 5% = 30; positive but below 5% = 15; zero or below = 0.
- RSI: 35 inclusive to 40 exclusive = 20; 0 to below 35 = 10; 40–100 = 0.
- Yield: at least 3% = 10; 2% inclusive to below 3% = 5; 0 to below 2% = 0; above 15% is invalid.
- Missing/invalid factors make the aggregate score and priority UNKNOWN, while valid factor contributions remain visible. No imputation.
- Priority bands: 70–100 PRIORITIZE, 50–69 STANDARD, 0–49 DEPRIORITIZE. These do not reject existing recommendations. Keep tracking every signal, including missing-data cases and lower priorities.

Use only stored alert-time features. Future outcomes are used solely for group comparison. Each row has identity, original timestamp, score, component values/points/maxima/rules, status and cohort. The report compares all delivered signals, priority groups and each factor's point groups separately, with mature/active/excluded and metric coverage counts, T+20 total and hypothetical 0.20%-cost-adjusted returns, paired SPY excess, drawdown and close-target hits. Cost assumption is a sensitivity, not actual brokerage charges. Individual components are correlated: groups do not establish causal contribution or prove that removing a factor improves returns.

## Offline validation and calibration

Seven new focused tests observed failing before implementation and passing after implementation (exit 0). Exact accepted 46-record private state SHA-256 dab33810ec0f492cfcc59682d1c515af2de2e7c83df9437ef47fec95c46658c0, cutoff 2026-12-09; 40 FROZEN, 4 ACTIVE, 2 EXCLUDED. Offline calibration report SHA-256 8df85841d671108681167445bc0bb2a06bcbd1d3b9332be88c0f2143ed89a616. Original state unchanged; no market requests. The calibration used a provisional future boundary solely to classify all known records as historical. The Samsung 47th record is not in this laptop snapshot.

| Historical priority | Mature | Positive total | Median total % | Median net % (0.20 cost) | Beat SPY | Median excess pp |
|---|---:|---:|---:|---:|---:|---:|
| All | 40 | 21 | +0.2278 | +0.0278 | 20 | +0.1250 |
| Prioritize | 20 | 13 | +0.9799 | +0.7800 | 12 | +2.9095 |
| Standard | 9 | 4 | -0.4631 | -0.6631 | 5 | +0.4088 |
| Deprioritize | 9 | 2 | -1.9730 | -2.1730 | 2 | -3.5401 |
| Unknown | 2 | 2 | +2.2425 | +2.0425 | 1 | +1.4265 |

The prioritized group includes the worst observed drawdown (-14.2387%). No claim of demonstrated edge or acceptable risk. No production suppression. This study is conditional on delivered signals and cannot evaluate opportunities never delivered by the current scanner. Historical priority label unavailable. No public private history, scores, vendor bars or credentials.

## Use and remaining gates

CLI: python -B tools/dqp_shadow_scoring.py --state PRIVATE_VERIFIED_STATE_JSON --state-sha256 EXPECTED_SHA256 --registered-at ACTUAL_POLICY_MERGE_TIMESTAMP_UTC

Use a verified P1 sanitized state artifact or accepted local state; redirect stdout only to private storage. No source modification or upload is performed by the CLI. After merge, start prospective scoring using the actual policy registration boundary and only verified P1 evidence. Preserve prospective and historical denominators separately. Natural unattended P1 acceptance remains the next operational gate. Shadow report scheduling and private/Telegram reporting integration are not implemented or deployed by this PR; design the smallest read-only consumer of existing P1 evidence after that acceptance, without altering P1 or creating a second uploader. Evaluate prospective mature signals and missed winners, drawdown, costs and SPY comparisons before any production policy proposal. Minimum review sample and risk tolerance to be agreed before changing production rules. Strategy remains UNPROVEN/HOLD.
