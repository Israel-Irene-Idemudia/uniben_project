# Exam-season load preparation (7.8)

The k6 journey in tools/release/load.mjs models configured ordinary reads plus an objective session start, issued-option answer saves and submission. It uses distinct synthetic accounts, server-issued question/session IDs and unique idempotency keys. Answer choices are synthetic first-option selections, never privileged answer keys. Existing XP amounts/caps apply unchanged; competitive XP remains disabled. Dynamic URLs/tokens and response bodies are excluded from script messages and default metric tags.

## Required private operator configuration

All values are explicit environment inputs, not approved business defaults:

- LOAD_ACK must be isolated-synthetic-staging. This acknowledgement does not prove isolation: independently verify separate database/bucket/outbound blocks using staging.md before any run.
- LOAD_BASE_URL is the verified HTTPS staging origin. LOAD_VUS, LOAD_DURATION, LOAD_TIMEOUT and LOAD_PAUSE_SECONDS come from the approved D-6 cohort/scenario; no load values are seeded.
- LOAD_TOKENS_JSON contains at least one distinct synthetic bearer token per virtual user, supplied privately and never checked into Git. Separate users prevent accidental same-student concurrency from masquerading as cohort load. Do not export full process environment or use verbose HTTP debug output.
- LOAD_READ_PATHS_JSON explicitly selects the allowed ordinary-read endpoints. The selected paths and request mix must be recorded; do not extrapolate a small synthetic test to the exam-season population.
- LOAD_SESSION_CONFIG_JSON is a reviewed objective practice/competitive configuration and published synthetic bank/topic/course. Competitive mode requires its own explicit positive server clock. LOAD_RUN_ID is a unique safe identifier for the run; reusing it can replay previous requests instead of measuring new work.

Run `k6 run tools/release/load.mjs` only after D-6 and D-10 are settled. The ordinary_read_ms threshold is the SRS p95 under 500 ms; unexpected response counts must remain zero for this scripted journey. HTTP errors, rate limits and clock expiry are reported as failures, not hidden retries. Keep real production throttles enabled and include realistic pacing/accounts. Inspect metrics for each tagged ordinary path as well as the aggregate; record database plans/resources, worker/cache topology, job pressure and completed iterations. Compare the named beta cohort first, then approved full-university scenarios. No guessed attempt policy or reward multiplier is introduced.

Six Node tests validate the pure configuration module, and Node syntax-check validates the k6 script. k6 is not installed in this environment: no live k6 run or performance result is claimed. PostgreSQL query-plan inspection, D-6 cohort/device/budget, staging topology, both-client network/device tests and live p95 evidence remain release gates.
