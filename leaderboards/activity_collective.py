"""D-18 v1 activity points, frozen membership and exact normalized rankings."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from accounts.models import StudentDepartmentHistory, StudentEligibilityEvent
from common.flags import is_enabled
from common.services import log_audit
from core.models import Department, Faculty, University
from .models import (CollectiveActivity, CollectiveActivityReview, CollectiveMember,
    CollectiveMembershipFreeze, CollectiveRankingCorrection, CollectiveSnapshot, SeasonContributionRules)

ACTIVITY_RULES = {
    "practice": {"category": "academic", "points": 5, "count_cap": 6},
    "assessment": {"category": "academic", "points": 5, "count_cap": 3, "minimum_percent": 80},
    "quest": {"category": "quests", "points": 5, "count_cap": 4},
    "participation": {"category": "participation", "points": 5, "count_cap": 3},
    "contribution": {"category": "community", "points": 10, "count_cap": 2},
}
V1_POLICIES = {"point_basis": "verified_activity_points", "cap_period": "week", "membership": "frozen_verified_start",
    "denominator": "eligible_members_including_inactive", "rounding": "half_up_2dp", "ties": "exact_rational_competition",
    "minimum_members": 5, "minimum_contributors": 5, "category_caps": {"academic": 45, "quests": 20, "participation": 15, "community": 20},
    "activity_rules": ACTIVITY_RULES}


def is_v1(data):
    policies = data.get("policies")
    return isinstance(policies, dict) and policies.get("point_basis") == "verified_activity_points"


def configuration_problems(data):
    policies = dict(data.get("policies", {}))
    divisions = policies.pop("divisions", [])
    if not isinstance(divisions, list):
        return ["Divisions require explicitly configured membership ranges and group thresholds."]
    previous_max, names = 0, set()
    for division in divisions:
        if not isinstance(division, dict) or set(division) != {"name", "min_members", "max_members", "min_groups"}:
            return ["Each division needs name/min_members/max_members/min_groups."]
        if not isinstance(division["name"], str) or not division["name"].strip() or division["name"] in names:
            return ["Division names must be unique and nonempty."]
        if any(type(division[key]) is not int or division[key] < 1 for key in ("min_members", "max_members", "min_groups")) or division["min_members"] <= previous_max or division["max_members"] < division["min_members"]:
            return ["Membership ranges must be ordered, disjoint positive intervals with explicit minimum group counts."]
        previous_max = division["max_members"]
        names.add(division["name"])
    if policies != V1_POLICIES or data.get("student_cap") != 100 or data.get("uncapped") or data.get("items"):
        return ["D-18 v1 requires the exact approved activity/category caps, normalized membership policy, no XP multipliers and a 100-point student cap."]
    if not data.get("university_id"):
        return ["D-18 v1 requires an explicit university scope."]
    return []


def _reviewer(actor, university_id):
    from .services import RuleSetError
    from accounts.account_state import ACTIVE, get_account_state
    from news.services import university_id_for
    if not actor or not actor.is_active or get_account_state(actor) != ACTIVE or not actor.has_perm("leaderboards.verify_collective_activity"):
        raise RuleSetError("Collective evidence review permission required.")
    if not actor.is_superuser and university_id_for(actor) != university_id:
        raise RuleSetError("Reviewers must belong to the evidence university.")


def freeze_membership(binding):
    from .services import RuleSetError
    season = binding.season
    if not is_v1(binding.configuration):
        return None
    if season.university_id != binding.university_id or season.kind != "week" or not season.calendar_timezone:
        raise RuleSetError("D-18 v1 requires a scoped university weekly calendar.")
    if timezone.now() < season.starts_at:
        raise RuleSetError("Membership cannot be frozen before the actual cutoff.")
    with transaction.atomic():
        binding = SeasonContributionRules.objects.select_for_update().get(pk=binding.pk)
        existing = CollectiveMembershipFreeze.objects.filter(binding=binding).first()
        if existing:
            return existing
        latest = StudentEligibilityEvent.objects.filter(user_id=OuterRef("user_id"), created_at__lte=season.starts_at).order_by("-created_at", "-pk")
        events = StudentEligibilityEvent.objects.filter(pk=Subquery(latest.values("pk")[:1]),
            eligible=True, university_id=binding.university_id)
        frozen = CollectiveMembershipFreeze.objects.create(binding=binding, cutoff=season.starts_at, calendar_timezone=season.calendar_timezone)
        members = []
        for event in events.iterator():
            history = StudentDepartmentHistory.objects.filter(user_id=event.user_id, effective_from__lte=season.starts_at).order_by("-effective_from", "-pk").first()
            if not history or not history.department_id or not history.faculty_id or (history.effective_to and history.effective_to <= season.starts_at):
                continue
            if history.faculty.university_id != binding.university_id or history.department.faculty_id != history.faculty_id:
                continue
            members.append(CollectiveMember(freeze=frozen, user_id=event.user_id, faculty_id=history.faculty_id,
                department_id=history.department_id, eligibility_event=event))
        CollectiveMember.objects.bulk_create(members)
        log_audit(actor=None, action="collective.membership.freeze", target_type="SeasonContributionRules", target_id=binding.pk,
            reason="Frozen verified membership at university-local Monday cutoff", after={"member_count": len(members), "cutoff": season.starts_at.isoformat()})
        return frozen


def _current_eligible(member):
    # Membership stays frozen across transfers, but suspended/deleted/unverified
    # identities cannot contribute or inflate an official denominator.
    user = member.user
    from accounts.student_verification import eligibility
    return eligibility(user) == "eligible"


def scoring_inputs(*, binding, data):
    """Capture once for all archive scopes; retain private proof provenance."""
    frozen = CollectiveMembershipFreeze.objects.filter(binding=binding).first()
    if not frozen:
        return None
    corrected = {}
    for correction in frozen.corrections.select_related("user").order_by("version", "pk"):
        corrected[correction.user_id] = correction
    originals = {member.user_id: member for member in frozen.members.select_related("user").order_by("user_id")}
    originals.update(corrected)
    members = [member for member in originals.values() if not getattr(member, "excluded", False) and _current_eligible(member)]
    member_ids = {member.user_id for member in members}
    scores = defaultdict(int)
    counts = defaultdict(lambda: defaultdict(int))
    categories = defaultdict(lambda: defaultdict(int))
    activities = CollectiveActivity.objects.filter(university_id=binding.university_id, user_id__in=member_ids,
        occurred_at__gte=binding.season.starts_at, occurred_at__lt=binding.season.ends_at).select_related("ledger_entry").order_by("occurred_at", "pk")
    accepted_activity_ids = []
    for activity in activities:
        review = activity.reviews.order_by("-created_at", "-pk").first()
        if review and review.verdict != "cleared":
            continue
        from xp.models import XPLedgerEntry, XPQuarantine
        if activity.material_id and not activity.material.is_verified:
            continue
        ledger = activity.ledger_entry
        if activity.quest_progress_id:
            ledger = activity.quest_progress.ledger_entry
        if activity.material_id:
            ledger = XPLedgerEntry.objects.filter(user_id=activity.user_id, reason_code="material_verified", source_feature="materials", source_record_id=str(activity.material_id)).first()
        if ledger and ledger.quarantines.filter(state__in=XPQuarantine.EXCLUDING_STATES).exists():
            continue
        kind = "assessment" if hasattr(activity, "assessment_verification") else activity.kind
        rule = ACTIVITY_RULES[kind]
        user_id, category = activity.user_id, rule["category"]
        if counts[user_id][kind] >= rule["count_cap"]:
            continue
        room = min(data["student_cap"]-scores[user_id], V1_POLICIES["category_caps"][category]-categories[user_id][category])
        points = min(room, rule["points"])
        if points <= 0:
            continue
        counts[user_id][kind] += 1
        categories[user_id][category] += points
        scores[user_id] += points
        accepted_activity_ids.append(activity.pk)
    return {"members": [{"user_id": member.user_id, "faculty_id": member.faculty_id, "department_id": member.department_id} for member in members],
            "scores": dict(scores), "category_points": dict(categories), "activity_ids": accepted_activity_ids}


def calculate(*, binding, scope, data, inputs=None):
    from .services import RuleSetError
    if scope not in ("department", "faculty", "university"):
        raise RuleSetError("Unknown collective scope.")
    inputs = scoring_inputs(binding=binding, data=data) if inputs is None else inputs
    if inputs is None:
        return {"status": "membership_pending", "is_final": False, "reason": "No immutable start-of-period membership snapshot.", "entries": []}
    members = inputs["members"]
    scores = defaultdict(int, {int(key): value for key, value in inputs["scores"].items()})
    groups = defaultdict(list)
    for member in members:
        unit_id = binding.university_id if scope == "university" else member[scope+"_id"]
        groups[unit_id].append(member["user_id"])
    units = University.objects.filter(pk=binding.university_id) if scope == "university" else Faculty.objects.filter(university_id=binding.university_id) if scope == "faculty" else Department.objects.filter(faculty__university_id=binding.university_id)
    by_id = {unit.pk: unit for unit in units}
    rows = []
    for unit_id, user_ids in groups.items():
        numerator = sum(scores[user_id] for user_id in user_ids)
        denominator = len(user_ids)
        contributors = sum(scores[user_id] > 0 for user_id in user_ids)
        rows.append((Fraction(numerator, denominator), unit_id, numerator, denominator, contributors))
    return rank_rows(rows, by_id, data)


def rank_rows(rows, by_id, data):
    from .services import RuleSetError
    divisions = data["policies"].get("divisions", [])
    def division_for(size):
        return next((d for d in divisions if d["min_members"] <= size <= d["max_members"]), None)
    division_counts = defaultdict(int)
    for row in rows:
        division = division_for(row[3])
        if division and row[3] >= 5:
            division_counts[division["name"]] += 1
    rows.sort(key=lambda row: ((division_for(row[3]) or {}).get("min_members", 0), -row[0], row[1]))
    entries, last, rank, local_position, previous_division = [], None, 0, 0, object()
    for position, (score, unit_id, numerator, denominator, contributors) in enumerate(rows, 1):
        division = division_for(denominator)
        division_name = division["name"] if division else None
        if division_name != previous_division:
            local_position, last, previous_division = 0, None, division_name
        local_position += 1
        if score != last:
            rank, last = local_position, score
        division_ready = not divisions or (division is not None and division_counts[division_name] >= division["min_groups"])
        unit = by_id.get(unit_id)
        if not unit:
            raise RuleSetError("Frozen unit identity requires an audited registry correction.")
        displayed = (Decimal(numerator)/Decimal(denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        entries.append({"rank": rank, "position": position, "unit": {"id": unit.pk, "name": unit.name, "code": unit.code},
            "contribution": str(displayed), "total_points": numerator, "eligible_members": denominator,
            "active_contributors": contributors, "award_eligible": denominator >= 5 and contributors >= 5 and division_ready,
            "exact_score": {"numerator": numerator, "denominator": denominator}, "division": division_name,
            "division_position": local_position, "division_ready": division_ready})
    return {"status": "provisional", "is_final": False, "reason": "", "entries": entries}


@transaction.atomic
def record_activity(*, kind, source_id, actor=None, reason="Verified server activity", require_review=False):
    from decimal import Decimal
    from cbt.models import PastQuestionsSession
    from cbt.past_questions_practice import valid_practice_answer
    from quests.models import QuestProgress
    from events.models import EventRegistration
    from materials.models import Material
    from xp.models import XPLedgerEntry
    from .services import RuleSetError
    source, evidence, ledger = None, {}, None
    if kind in ("practice", "assessment"):
        source = PastQuestionsSession.objects.select_for_update().get(pk=source_id)
        answers = list(source.answers.all())
        if source.mode != "practice" or source.status != "submitted" or not source.university_id or not source.submitted_at or not answers or len(answers) != source.config.get("question_count") or not all(valid_practice_answer(a, source) for a in answers):
            raise RuleSetError("Only complete valid university-bound practice proofs qualify.")
        user, university_id, occurred = source.student, source.university_id, source.submitted_at
        source_key, fields = "practice:"+str(source.pk), {"practice_session": source}
        ledger = XPLedgerEntry.objects.filter(user=user, reason_code="past_questions_practice", source_feature="past_questions", source_record_id=str(source.pk)).first()
        if kind == "assessment":
            maximum, score = Decimal(source.result["max_score"]), Decimal(source.result["score"])
            if not source.config.get("topic") or maximum <= 0 or score*100 < maximum*80:
                raise RuleSetError("Verified topic assessments require at least 80 percent.")
            require_review = True
            evidence = {"score": str(score), "maximum": str(maximum), "minimum_percent": 80}
    elif kind == "quest":
        source = QuestProgress.objects.select_for_update().select_related("quest").get(pk=source_id)
        if source.state not in ("completed", "claimed") or not source.completed_at:
            raise RuleSetError("Only validated completed quests qualify.")
        user, university_id, occurred = source.user, source.quest.university_id, source.completed_at
        source_key, fields, ledger = "quest:"+str(source.pk), {"quest_progress": source}, source.ledger_entry
    elif kind == "participation":
        source = EventRegistration.objects.select_for_update().select_related("event").get(pk=source_id)
        if not source.attended_at or not source.verified_by_id:
            raise RuleSetError("Attendance must be verified by an authorized reviewer.")
        user, university_id, occurred = source.user, source.event.university_id, source.attended_at
        source_key, fields = "attendance:"+str(source.pk), {"attendance": source}
    elif kind == "contribution":
        source = Material.objects.select_for_update().select_related("department__faculty", "faculty").get(pk=source_id)
        faculty = source.department.faculty if source.department_id else source.faculty
        if not source.user_id or not source.is_verified or not faculty or not faculty.university_id:
            raise RuleSetError("Original contributions require verified owned university-scoped material.")
        user, university_id, occurred = source.user, faculty.university_id, timezone.now()
        source_key, fields = "material:"+str(source.pk), {"material": source}
        require_review = True
        evidence = {"originality_attested": True}
    else:
        raise RuleSetError("Unsupported collective proof type.")
    if not is_enabled("collective_v1", user):
        raise RuleSetError("D-18 v1 is disabled for this student.")
    if require_review:
        _reviewer(actor, university_id)
        if not (reason or "").strip():
            raise RuleSetError("An evidence review reason is required.")
    existing = CollectiveActivity.objects.filter(source_key=source_key).first()
    if existing:
        if existing.kind == "practice" and kind == "assessment":
            from .models import CollectiveAssessmentVerification
            verification, created = CollectiveAssessmentVerification.objects.get_or_create(activity=existing,
                defaults={"reviewer": actor, "score": score, "maximum": maximum, "reason": reason.strip()})
            if created:
                log_audit(actor=actor, action="collective.assessment.verify", target_type="CollectiveActivity", target_id=existing.pk,
                    reason=reason.strip(), after={"classification": "assessment", "no_duplicate_proof": True})
            return existing
        if existing.kind != kind:
            raise RuleSetError("This learning proof already contributes under another activity type.")
        return existing
    row = CollectiveActivity.objects.create(university_id=university_id, user=user, kind=kind, source_key=source_key,
        occurred_at=occurred, verified_by=actor if require_review else None, ledger_entry=ledger, evidence=evidence, **fields)
    log_audit(actor=actor if require_review else None, action="collective.activity.verify", target_type="CollectiveActivity", target_id=row.pk,
        reason=reason.strip(), after={"kind": kind, "user_id": user.pk, "university_id": university_id})
    return row


@transaction.atomic
def review_activity(*, activity_id, actor, verdict, reason):
    from .services import RuleSetError
    row = CollectiveActivity.objects.select_for_update().get(pk=activity_id)
    _reviewer(actor, row.university_id)
    if verdict not in ("quarantined", "cleared", "confirmed") or not (reason or "").strip():
        raise RuleSetError("A supported verdict and reason are required.")
    previous = row.reviews.order_by("-created_at", "-pk").first()
    if previous and previous.verdict == verdict:
        return previous
    review = CollectiveActivityReview.objects.create(activity=row, verdict=verdict, reviewer=actor, reason=reason.strip())
    log_audit(actor=actor, action="collective.activity.review", target_type="CollectiveActivity", target_id=row.pk,
        reason=reason.strip(), before={"verdict": previous.verdict if previous else "verified"}, after={"verdict": verdict})
    return review


@transaction.atomic
def correct_archive(*, snapshot_id, actor, reason):
    from .services import RuleSetError
    from notifications.inbox import create_notification
    snapshot = CollectiveSnapshot.objects.select_for_update().select_related("binding__season").get(pk=snapshot_id)
    _reviewer(actor, snapshot.binding.university_id)
    if not (reason or "").strip() or not is_v1(snapshot.binding.configuration):
        raise RuleSetError("An approved v1 archive and correction reason are required.")
    result = calculate(binding=snapshot.binding, scope=snapshot.scope, data=snapshot.binding.configuration)
    previous = snapshot.corrections.order_by("-version").first()
    if result["entries"] == (previous.entries if previous else snapshot.entries):
        return previous
    correction = CollectiveRankingCorrection.objects.create(snapshot=snapshot, version=(previous.version+1 if previous else 1),
        entries=result["entries"], reviewer=actor, reason=reason.strip())
    log_audit(actor=actor, action="collective.archive.correct", target_type="CollectiveSnapshot", target_id=snapshot.pk,
        reason=reason.strip(), after={"version": correction.version})
    freeze = CollectiveMembershipFreeze.objects.get(binding=snapshot.binding)
    recipient_ids = set(freeze.members.values_list("user_id", flat=True)) | set(freeze.corrections.values_list("user_id", flat=True))
    for user in get_user_model().objects.filter(pk__in=recipient_ids):
        create_notification(user=user, category="leaderboard", title="Collective results corrected",
            message="A reviewed correction changed your university collective results. View the updated archive.",
            key=f"collective-correction:{correction.pk}:{user.pk}", deep_link="/leaderboards")
    return correction


@transaction.atomic
def correct_membership(*, binding_id, user_id, department_id, excluded, actor, reason):
    from .models import CollectiveMembershipCorrection
    from .services import RuleSetError
    binding = SeasonContributionRules.objects.select_for_update().select_related("season").get(pk=binding_id)
    _reviewer(actor, binding.university_id)
    if not is_v1(binding.configuration) or not (reason or "").strip() or type(excluded) is not bool:
        raise RuleSetError("A supported membership correction and reason are required.")
    frozen = CollectiveMembershipFreeze.objects.get(binding=binding)
    department = Department.objects.select_related("faculty").get(pk=department_id, faculty__university_id=binding.university_id)
    event = StudentEligibilityEvent.objects.filter(user_id=user_id, created_at__lte=frozen.cutoff).order_by("-created_at", "-pk").first()
    if not event or not event.eligible or event.university_id != binding.university_id:
        raise RuleSetError("Missing eligible cutoff evidence cannot be manufactured by a membership correction.")
    previous = frozen.corrections.filter(user_id=user_id).order_by("-version").first()
    original = frozen.members.filter(user_id=user_id).first()
    current = previous or original
    before = {"department_id": current.department_id, "faculty_id": current.faculty_id, "excluded": getattr(current, "excluded", False)} if current else {}
    if before == {"department_id": department.pk, "faculty_id": department.faculty_id, "excluded": excluded}:
        return previous
    row = CollectiveMembershipCorrection.objects.create(freeze=frozen, user_id=user_id, version=previous.version+1 if previous else 1,
        faculty_id=department.faculty_id, department=department, excluded=excluded, before=before, reviewer=actor, reason=reason.strip())
    log_audit(actor=actor, action="collective.membership.correct", target_type="CollectiveMembershipFreeze", target_id=frozen.pk,
        reason=reason.strip(), before=before, after={"user_id": user_id, "department_id": department.pk, "excluded": excluded, "version": row.version})
    return row
