"""Executable Release 1 backend catalogue; probes use synthetic, absent IDs.

Successful domain mutations are covered by the linked app test modules, not
fabricated by this boundary matrix. Future-release and client-owned routes are
not silently treated as shipped backend endpoints.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Contract:
    method: str
    path: str
    status: int
    keys: tuple[str, ...] = ()
    public: bool = False


EMPTY_UUID = "00000000-0000-4000-8000-000000000001"
SESSION = f"past-questions/sessions/{EMPTY_UUID}"
CONTRACTS = [
    *[Contract(method, path, 404) for method, path in (
        ("GET", "staff/contributions"), ("GET", "staff/contributions/999999/file"),
        ("GET", "staff/coins/rules"), ("GET", "staff/coins/catalogue"),
        ("POST", "staff/coins/rules"), ("POST", "staff/coins/catalogue"))],
    Contract("GET", "contributions", 404),
    Contract("POST", "contributions", 404),
    Contract("POST", "contributions/999999/review", 404),
    *[Contract(method, path, 404) for method, path in (
        ("GET", "coins/wallet"), ("GET", "coins/ledger"), ("GET", "coins/policy"),
        ("GET", "coins/catalogue"), ("GET", "coins/inventory"),
        ("POST", "coins/purchases"), ("POST", "coins/equipment"))],
    *[Contract(method, path, 404) for method, path in (
        ("GET", "theory/submissions/999999"),
        ("POST", f"theory/practice/{EMPTY_UUID}/answers/999999/feedback"),
        ("POST", "theory/rubrics"), ("POST", "theory/practice"),
        ("PUT", f"theory/practice/{EMPTY_UUID}/answers/999999"),
        ("POST", f"theory/practice/{EMPTY_UUID}/submit"), ("GET", f"theory/practice/{EMPTY_UUID}/review"),
        ("POST", "theory/submissions/999999/grade"), ("POST", "theory/submissions/999999/verify"),
        ("POST", "theory/submissions/999999/appeals"), ("POST", "theory/submissions/999999/resolve"))],
    *[Contract(method, path, 404) for method, path in (
        ("GET", "tournaments"), ("POST", "tournaments"), ("GET", "tournaments/999999"),
        ("POST", "tournaments/999999/enter"), ("POST", "tournaments/999999/submit"),
        ("GET", "tournaments/999999/standings"), ("GET", "tournaments/999999/manage"), ("POST", "tournaments/999999/manage"),
        ("GET", "tournaments/entries/999999/review"), ("POST", "tournaments/entries/999999/review"),
        ("GET", "tournaments/999999/appeals"), ("POST", "tournaments/999999/appeals"), ("POST", "tournament-appeals/999999/resolve"))],
    Contract("POST", "moderation/quarantines/999999/rereview", 403),
    Contract("POST", "collective/memberships/999999/correct", 404),
    Contract("POST", "collective/activities/verify", 404),
    Contract("POST", "collective/activities/999999/review", 404),
    Contract("POST", "collective/archives/999999/correct", 404),
    Contract("GET", "me/verification", 404),
    Contract("POST", "me/verification/email", 404),
    Contract("POST", "me/verification/confirm", 404),
    Contract("POST", "students/999999/verification", 404),
    Contract("POST", "me/rewards/check-in", 404),
    Contract("GET", "past-questions/topics", 200, ("results", "next_cursor")),
    Contract("GET", "learning/courses/999999/costs", 404),
    Contract("POST", "ai/rag", 404),
    Contract("GET", "learning/courses", 404),
    Contract("GET", "learning/courses/999999", 404),
    Contract("POST", "learning/courses/999999/publish", 404),
    Contract("PATCH", "learning/sections/999999/progress", 404),
    Contract("GET", "learning/sections/999999/audio/original", 404),
    Contract("POST", "learning/sources/999999/rights", 404),
    Contract("GET", "learning/explanations", 404),
    Contract("POST", "learning/explanations/999999/review", 404),
    Contract("POST", "learning/sections/999999/pipeline", 404),
    Contract("GET", "classrooms/999999/courses", 404),
    Contract("POST", "classrooms/999999/courses", 404),
    Contract("POST", "ai/chat", 404),
    Contract("POST", "ai/transcribe", 404),
    Contract("GET", "classrooms", 404),
    Contract("POST", "classrooms", 404),
    Contract("GET", "classrooms/999999", 404),
    Contract("POST", "classrooms/999999/join", 404),
    Contract("POST", "classrooms/999999/manage", 404),
    Contract("PATCH", "classrooms/999999/consent", 404),
    Contract("GET", "classrooms/999999/assignments", 404),
    Contract("POST", "classrooms/999999/assignments", 404),
    Contract("GET", "classrooms/999999/assignments/999999/submissions", 404),
    Contract("POST", "classrooms/999999/assignments/999999/submissions", 404),
    Contract("POST", "classrooms/999999/submissions/999999/review", 404),
    Contract("GET", "classrooms/999999/practices", 404),
    Contract("POST", "classrooms/999999/practices", 404),
    Contract("POST", "classrooms/999999/practices/999999/start", 404),
    Contract("GET", "me/badges", 404),
    Contract("GET", "me/visibility", 404),
    Contract("PATCH", "me/visibility", 404),
    Contract("GET", "me/friends", 404),
    Contract("GET", "students/999999", 404),
    Contract("POST", "students/999999/relationship", 404),
    Contract("GET", "health", 200, ("status",), True),
    Contract("GET", "ready", 200, ("status",), True),
    *[Contract("GET", p, 200, ("results",), True) for p in ("universities", "faculties", "departments")],
    Contract("GET", "me", 200, ("id", "private", "profile_complete")),
    Contract("PATCH", "me", 200, ("id", "private")),
    Contract("GET", "me/progress", 200, ("xp_total", "personal_rank", "department_rank")),
    Contract("GET", "me/export", 200, ("account", "profile", "generated_at")),
    Contract("POST", "me/department-change", 400),
    Contract("POST", "auth/world-handoff", 201, ("token", "expires_in")),
    Contract("POST", "auth/world-handoff/exchange", 400, public=True),
    Contract("GET", "me/xp", 200, ("results",)),
    Contract("GET", "rewards/catalog", 200, ("results",)),
    Contract("GET", "rewards/redemptions", 200, ("results",)),
    Contract("POST", "rewards/redeem", 400),
    Contract("GET", "seasons/current", 200, ("week", "term")),
    Contract("GET", "scoring-rules", 200, ("rule_set",)),
    Contract("GET", "leaderboards/department/lifetime", 200, ("entries", "me", "scope")),
    Contract("GET", "contribution-categories", 200, ("categories",)),
    Contract("GET", "collective-leaderboards/department/season", 200, ("status", "is_final", "entries")),
    Contract("GET", "collective-previews/department/season", 403),
    Contract("GET", "quests/for-me", 200, ("results",)),
    Contract("POST", "quests/999999/accept", 404),
    Contract("POST", "quests/999999/complete", 404),
    Contract("POST", "events/999999/register", 404),
    Contract("GET", "past-questions/sessions", 200, ("results",)),
    Contract("POST", "past-questions/sessions", 400),
    Contract("GET", "past-questions/performance", 200, ("results",)),
    Contract("GET", SESSION, 404),
    Contract("PUT", SESSION + "/answers/999999", 400),
    Contract("POST", SESSION + "/answers/999999/check", 404),
    Contract("POST", SESSION + "/submit", 404),
    Contract("GET", SESSION + "/review", 404),
    Contract("GET", "news", 200, ("results",)),
    Contract("GET", "news/999999", 404),
    Contract("GET", "feed", 200, ("status", "results")),
    Contract("POST", "feed/missing/interaction", 400),
    Contract("GET", "notifications", 200, ("results",)),
    Contract("POST", "notifications/999999/read", 404),
    Contract("GET", "me/notification-preferences", 200, ("quiet_start", "daily_cap")),
    Contract("PATCH", "me/notification-preferences", 200, ("quiet_start", "daily_cap")),
    Contract("POST", "devices/push-token", 400),
    Contract("POST", "reports", 400),
    Contract("GET", "moderation/reports", 403),
    Contract("POST", "moderation/reports/999999/action", 403),
    Contract("GET", "appeals", 200, ("results",)),
    Contract("POST", "appeals", 400),
    Contract("POST", "moderation/appeals/999999/decision", 403),
    Contract("GET", "moderation/quarantines", 403),
    Contract("POST", "moderation/quarantines/999999/review", 403),
    Contract("GET", "communities", 200, ("results",)),
    Contract("GET", "communities/department/999999", 404),
]

# D-11: minimum catalogue entries with no current agreed backend implementation.
CATALOGUE_GAPS = {
    "GET /past-questions/topics": "No v1 topic-discovery route; confirm client contract before release.",
    "world/avatar/POI contracts": "Client-owned BE-03/BE-18; Javin must supply integration evidence.",
}
