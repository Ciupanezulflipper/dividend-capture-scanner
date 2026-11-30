# DQP — November 30 cron startup incident

Status: STARTUP RECOVERY PASSED (founder-reported reboot evidence); first naturally occurring post-repair scanner run pending. Do not mark end-to-end operation restored until a fresh unattended run and heartbeat are verified.

## Evidence

November 30 read-only phone export: 36 records; 12,900 bytes; SHA-256 a053409e07990624d137a2652f2a07a5e9a54e9e424b9b12252b75dbd1b4176b. Laptop ignored evidence path .runtime/evidence/2026-11-30-operational-audit/dqp-operational-audit-20261130-173740.txt. Runtime HEAD 140f1b7905dcc8dadfaf190c03c1d7dc24470799; crontab America/New_York, 0 10 * * 1-5, one identified run_bot.sh entry.

- Nov 10, 11, 12, 13, 16, 17, 23, 24: 8 successful runs, 503 symbols each, 0 recorded provider errors, verified heartbeat; about 15–19 minutes per run.
- Nov 18: wrapper 72.17% provider error rate (363/503), scanner's internal health incorrectly showed 0 provider errors for that run; heartbeat transport failure, exit 23. Nov 19/20: preflight failure, no scanner execution recorded. Nov 23 network recovery notice delivered.
- Nov 25, 27, 30: no matching run-health artifact in export at Nov 30 17:37 EET. Nov 26 market holiday; cron is weekday-based, not holiday-aware. Do not equate missing artifacts with proven absence of execution.
- Nov 10 production logs show one CVX and one heartbeat; Nov 11/12 one heartbeat each. User-provided Telegram messages show additional differently formatted messages, including repeat MPC/PSX/VLO and CVX. Source of extra notifications remains UNKNOWN; no deduplication repair justified. 42-record history not inflated.
- Four unique November entries MPC/VLO/PSX/CVX matched stored history and cached alert-day high/low ranges, not prior session closes. Exact quote observation timestamps remain unknown.

## Startup failure and repair

Founder console output: pgrep -a -x crond returned CROND_NOT_RUNNING; sv up crond failed with runsv not running. Current profile start-services.sh exports SVDIR/LOGDIR then delegates to BotA watchdog; existing boot script expects that startup path and its shared recovery guard is disabled. Prior start-crond deliberately refused unsupervised bare cron. Historical boot log Nov 24 22:20:37 EET: WARN: runit unavailable; refusing to spawn bare crond outside supervision. Exact reason supervisor stopped not established. Do not reactivate retired BotA local services.

Temporary isolated runsv cron service started PID 2337, crond 2340, log 2339. Founder authorized replacement of ~/.termux/boot/start-crond only, backed up outside boot tree at ~/.dqp-recovery/start-crond.before-20261130. New script requests wake-lock, recognizes healthy single supervised cron, refuses disabled service/unverified existing cron or unrelated running supervisors, starts isolated runsv for existing cron service only when needed, verifies supervised PID. No new cron entry or scanner code changes. Shared boot/profile scripts unchanged by this repair. Existing cron may also contain other jobs; no claim that all BotA processes were independently inspected. Source script is device-local; do not deploy an unverified copy or overwrite working configuration.

Founder supplied on-device syntax/activation output at 19:59 EET: WAKE_LOCK=REQUESTED, PASS: Cron already supervised; no duplicate start, crond PID 2340. Subsequent reported normal reboot output: isolated supervisor requested PID 27462; crond PID 27485, log PID 27484; pgrep showed one crond; sv status run; PASS: One supervised cron process verified. No independent post-reboot process inventory or file hash captured in this documentation step. Boot recovery is evidenced, not proof of long-term Android background availability.

## Decision and next gate

Founder approved retaining entire dynamically refreshed S&P 500 universe; no fixed watchlist; full US-listed expansion deferred. Preserve research phase closeout and existing strategy. No new schedule, paid services, full-cohort rerun or manual scan.

Next scheduled run December 1 10:00 New York / 17:00 Bucharest. Verify existing fresh run-health and structured Telegram heartbeat after completion, full universe, provider status, duplicate absence in observed delivery, and price observation freshness if new alert. Zero new alerts is valid. If only a heartbeat is provided, distinguish it from independent runtime proof. Do not force a scan or send a canary. If acceptance passes, close startup incident; investigate duplicate path or intermittent network only on new evidence. Android force-stop can still prevent boot/background execution.
