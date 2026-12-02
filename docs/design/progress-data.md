# Phase 4.9 - Profile progression

The owner clarified that department_rank is the student's personal position within their department, not a department collective rank. personal_rank uses the existing university personal board. The scalar progress ranks use lifetime personal standings alongside the existing lifetime XP/level fields, exposed explicitly as rank_period: lifetime. Week and season standings remain available through the existing leaderboard endpoint.

All ranks reuse existing server-computed positive-award scoring, history, exclusion and competition-tie behavior. Opening balances and adjustments can affect level/balance without fabricating board positions. Unranked, suspended or incomplete scopes return null. A mismatched department hierarchy is not used to expose another university's scope.

suggested_activities is a bounded preview (at most 10) of the caller's available authored quests, excluding only that caller's completed/claimed progress. Nominal XP and target type come from configuration. No suggestions are made for a disabled/exhausted quest XP rule or absent current department history. Cards identify the personal ranks they can help and explicitly remain subject to source validation, caps and diminishing returns; they do not promise an award or rank movement. The full activity feed remains cursor-paginated at /quests/for-me. No quest/progress rows are created by reading profile progress.

Focused rank/profile regression tests: 26 passed. No migration is required. Collective scoring remains blocked on D-18 and is not inferred from this field. Final integration results are recorded in PROGRESS.md.

Final integration: 506 tests run, 501 passed, 5 PostgreSQL-only skips, no failures/errors. System/migration checks passed. A final authoring guard also prevents publishing quests against unpublished Past Questions targets. The known materials-ordering test passed in this run, with no unrelated fix applied.
