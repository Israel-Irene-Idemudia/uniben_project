"""Collective infrastructure. Draft examples and proposed policies are not defaults."""
from collections import defaultdict
from decimal import Decimal
import hashlib
import json

from django.db import connection, transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from common.services import log_audit
from core.models import Department, Faculty
from seasons.models import Season
from .boards import _scores_sql, resolve_window, window_for_season
from .models import CONTRIBUTION_CATEGORIES, CollectiveSnapshot, ContributionRuleApproval, ContributionRuleSet, SeasonContributionRules
from .services import RuleSetError, compute_configured_contribution, readiness_problems, snapshot

# Supported preview semantics, never seeded or assigned to a real rule set.
# Their presence in code is not policy approval; authors must configure and
# explicitly approve exact data before activation/binding.
SUPPORTED_PREVIEW_POLICIES = {
    "point_basis": "weighted_awarded_xp", "adjustments": "exclude", "spending": "ignore",
    "cap_period": "leaderboard_period", "revisions": "next_season",
    "university_defaults": "global_with_overrides", "ties": "competition", "membership": "historical",
}


def configuration(rule_set) -> dict:
    data = snapshot(rule_set)
    data.pop("state", None)
    return data


def configuration_hash(rule_set) -> str:
    data = json.dumps(configuration(rule_set), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def matching_approval(rule_set):
    return rule_set.approvals.filter(configuration_hash=configuration_hash(rule_set)).order_by("-id").first()


def configuration_problems(data: dict) -> list:
    from .activity_collective import is_v1, configuration_problems as v1_problems
    if is_v1(data):
        return v1_problems(data)
    problems = []
    if data.get("policies") != SUPPORTED_PREVIEW_POLICIES:
        problems.append("An explicitly reviewed supported policy configuration is required.")
    if {i.get("category") for i in data.get("items", [])} != {key for key, _ in CONTRIBUTION_CATEGORIES}:
        problems.append("Explicit action mappings for all four approved categories are required.")
    if data.get("student_cap") is None and not data.get("uncapped"):
        problems.append("A per-student cap or an explicit uncapped decision is required.")
    for item in data.get("items", []):
        if item.get("weight") is None:
            problems.append("Every activity needs an explicit weight.")
    return problems


def approve_rule_set(rule_set, *, actor, reason: str, policies_approved: bool = False):
    if not actor or not actor.is_staff or not actor.has_perm("leaderboards.approve_contribution_rules"):
        raise RuleSetError("Business approval permission is required.")
    if not reason or not reason.strip() or policies_approved is not True:
        raise RuleSetError("Explicit numeric/policy approval and a reason are required.")
    with transaction.atomic():
        rule_set = ContributionRuleSet.objects.select_for_update().get(pk=rule_set.pk)
        try:
            rule_set.full_clean()
            for item in rule_set.items.all():
                item.full_clean()
        except ValidationError as exc:
            raise RuleSetError(str(exc))
        problems = readiness_problems(rule_set) + configuration_problems(configuration(rule_set))
        if problems:
            raise RuleSetError(problems)
        existing = matching_approval(rule_set)
        if existing:
            return existing
        approval = ContributionRuleApproval.objects.create(rule_set=rule_set, configuration_hash=configuration_hash(rule_set), approved_by=actor, reason=reason.strip())
        log_audit(actor=actor, action="contribution_rules.approve", target_type="ContributionRuleSet", target_id=rule_set.pk, reason=reason, after={"configuration_hash": approval.configuration_hash})
        return approval


def bind_season_rules(season, university, rule_set, *, actor, reason: str):
    if not actor or not actor.has_perm("leaderboards.activate_contributionruleset") or not reason or not reason.strip():
        raise RuleSetError("Activation permission and a reason are required.")
    with transaction.atomic():
        season = Season.objects.select_for_update().get(pk=season.pk)
        if season.state != Season.STATE_SCHEDULED:
            raise RuleSetError("Rules can only be assigned before a season opens.")
        rule_set = ContributionRuleSet.objects.select_for_update().get(pk=rule_set.pk)
        approval = matching_approval(rule_set)
        data = configuration(rule_set)
        if rule_set.state != "active" or approval is None or configuration_problems(data):
            raise RuleSetError("An active, approved and complete configuration is required.")
        from .activity_collective import is_v1
        if is_v1(data):
            if season.university_id != university.pk or season.kind != "week" or season.starts_at <= timezone.now():
                raise RuleSetError("D-18 v1 binds only future scoped university weeks.")
            from seasons.services import _scoped_window, SeasonError
            try:
                _scoped_window(season.kind, season.starts_at, season.ends_at, season.calendar_timezone)
            except SeasonError:
                raise RuleSetError("A valid university-local Monday calendar is required.") from None
        if rule_set.university_id not in (None, university.pk):
            raise RuleSetError("The rule set belongs to another university.")
        previous = SeasonContributionRules.objects.filter(season=season, university=university).first()
        if previous:
            if previous.approval_id == approval.pk:
                return previous
            raise RuleSetError("This season already has immutable contribution rules.")
        binding = SeasonContributionRules.objects.create(season=season, university=university, rule_set=rule_set, approval=approval, configuration=data)
        log_audit(actor=actor, action="contribution_rules.bind", target_type="Season", target_id=season.pk, reason=reason, after={"university_id": university.pk, "rule_set_id": rule_set.pk})
        return binding


def _unavailable(reason, status="awaiting_approval"):
    return {"status": status, "is_final": False, "reason": reason, "entries": []}


def calculate_collective(*, university, scope: str, window, data: dict) -> dict:
    problems = configuration_problems(data)
    if problems:
        return _unavailable(" ".join(problems))
    from .activity_collective import is_v1, calculate
    if is_v1(data):
        binding = SeasonContributionRules.objects.filter(university=university, season=window.season).select_related("season").first()
        if binding is None:
            return _unavailable("Approved rules require a frozen weekly membership binding.", "membership_pending")
        return calculate(binding=binding, scope=scope, data=data)
    if scope not in ("department", "faculty"):
        raise RuleSetError("Unknown collective scope.")
    units = list(Department.objects.filter(faculty__university=university).order_by("pk") if scope == "department" else Faculty.objects.filter(university=university).order_by("pk"))
    if not units:
        return {"status": "provisional", "is_final": False, "reason": "", "entries": []}
    sql, params = _scores_sql(scope, None, window, by_action=True)
    unit_ids = [u.pk for u in units]
    sql = "SELECT unit_id, user_id, action_code, xp FROM (" + sql + ") source WHERE unit_id IN (" + ",".join(["%s"] * len(unit_ids)) + ")"
    with connection.cursor() as cursor:
        cursor.execute(sql, params + unit_ids)
        rows = cursor.fetchall()
    grouped = defaultdict(lambda: defaultdict(dict))
    for unit_id, user_id, code, amount in rows:
        grouped[user_id][unit_id][code] = int(amount)
    totals = defaultdict(lambda: Decimal("0"))
    for user_units in grouped.values():
        combined = defaultdict(int)
        parts = {}
        for unit_id, actions in user_units.items():
            parts[unit_id] = compute_configured_contribution(data, actions)
            for code, amount in actions.items():
                combined[code] += amount
        # Do not invent proportional or chronological allocation when a
        # student's period cap would have to be shared across changed units.
        if sum(parts.values(), Decimal("0")) != compute_configured_contribution(data, combined):
            return _unavailable("Cross-unit contribution-cap allocation requires an approved policy.", "policy_pending")
        for unit_id, points in parts.items():
            totals[unit_id] += points
    by_id = {u.pk: u for u in units}
    ordered = sorted(((unit_id, points) for unit_id, points in totals.items() if points > 0), key=lambda pair: (-pair[1], pair[0]))
    entries, last, rank = [], None, 0
    for position, (unit_id, points) in enumerate(ordered, 1):
        if points != last:
            rank, last = position, points
        unit = by_id[unit_id]
        entries.append({"rank": rank, "position": position, "unit": {"id": unit.pk, "name": unit.name, "code": unit.code}, "contribution": str(points)})
    return {"status": "provisional", "is_final": False, "reason": "", "entries": entries}



def preview_collective(rule_set, *, university, scope, window):
    if rule_set.university_id not in (None, university.pk):
        raise RuleSetError("The draft belongs to another university.")
    data = configuration(rule_set)
    result = calculate_collective(university=university, scope=scope, window=window, data=data)
    if result["status"] == "provisional":
        result["status"] = "preview_unpublished"
    result["is_final"] = False
    return result


def collective_board(*, university, scope: str, period: str, season=None):
    if period == "lifetime":
        return _unavailable("Lifetime aggregation across scoring-rule versions is not approved.", "policy_pending")
    if season is not None:
        season = Season.objects.get(pk=season.pk)
    window = resolve_window(period, season, university_id=university.pk)
    if window is None:
        return _unavailable("There is no open season.", "no_open_season")
    binding = SeasonContributionRules.objects.select_related("approval", "season").filter(season=window.season, university=university).first()
    if binding is None:
        return _unavailable("No explicitly approved rules are bound to this season.")
    digest = hashlib.sha256(json.dumps(binding.configuration, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if binding.approval.configuration_hash != digest or binding.approval.rule_set_id != binding.rule_set_id:
        return _unavailable("The binding does not match its configuration approval.")
    if window.season.state == Season.STATE_CLOSED:
        archived = CollectiveSnapshot.objects.filter(binding=binding, scope=scope).first()
        if archived is None:
            return _unavailable("This closed collective board has no archive.", "archive_unavailable")
        correction = archived.corrections.order_by("-version").first()
        return {"status": archived.status, "is_final": archived.status == "archived", "reason": archived.reason,
                "entries": correction.entries if correction else archived.entries, "correction_version": correction.version if correction else 0, "rule_set_id": binding.rule_set_id, "configuration_hash": binding.approval.configuration_hash, "configuration": binding.configuration}
    from .activity_collective import is_v1
    if scope == "university" and not is_v1(binding.configuration):
        return _unavailable("University collective normalization requires D-18 v1.", "policy_pending")
    result = calculate_collective(university=university, scope=scope, window=window, data=binding.configuration)
    return {**result, "rule_set_id": binding.rule_set_id, "configuration_hash": binding.approval.configuration_hash, "configuration": binding.configuration}


def archive_collective_boards(season) -> None:
    if not connection.in_atomic_block or season.state != Season.STATE_OPEN:
        raise RuleSetError("Collective archives require the season close transaction.")
    for binding in SeasonContributionRules.objects.filter(season=season).select_related("university"):
        from .activity_collective import is_v1, scoring_inputs, calculate
        from .models import CollectiveScoringEvidence
        v1 = is_v1(binding.configuration)
        inputs = scoring_inputs(binding=binding, data=binding.configuration) if v1 else None
        if v1:
            if inputs is None:
                raise RuleSetError("An official D-18 archive requires its immutable membership freeze.")
            CollectiveScoringEvidence.objects.create(binding=binding, inputs=inputs)
        scopes = ("department", "faculty", "university") if v1 else ("department", "faculty")
        for scope in scopes:
            result = calculate(binding=binding, scope=scope, data=binding.configuration, inputs=inputs) if v1 else calculate_collective(university=binding.university, scope=scope, window=window_for_season(season), data=binding.configuration)
            status = "archived" if result["status"] == "provisional" else result["status"]
            CollectiveSnapshot.objects.create(binding=binding, scope=scope, status=status, reason=result["reason"], entries=result["entries"])
