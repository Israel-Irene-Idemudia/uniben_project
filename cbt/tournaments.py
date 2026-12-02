"""Official objective tournaments with reviewed publication and appeal gates."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
import random
import secrets

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from accounts.account_state import ACTIVE, get_account_state
from accounts.student_verification import eligibility
from common.exceptions import ConflictError
from common.flags import is_enabled
from common.services import log_audit
from news.services import university_id_for
from .models import (Tournament, TournamentQuestion, TournamentEntry, TournamentAccommodation, TournamentAnomaly,
    TournamentIntegrityReview, TournamentResultVersion, TournamentAppeal, TournamentScoreCorrection)
from .past_questions_services import question_pool_for_university, _question_snapshot, create_issued_session, require_active
from .past_questions_serializers import EmptyInput

V1_RULES = {"version": "v1", "question_count": 20, "duration_seconds": 1200, "ranked_attempts": 1,
    "correct_mark": 1, "incorrect_mark": 0, "speed_bonus": False,
    "completion_xp": 10, "placement_xp": {"1": 30, "2": 20, "3": 10}}


def staff(actor, university_id, permission):
    if not actor or not actor.is_active or not actor.is_staff or get_account_state(actor) != ACTIVE or not actor.has_perm("cbt."+permission):
        raise PermissionDenied("Official tournament staff permission required.")
    if not actor.is_superuser and university_id_for(actor) != university_id:
        raise PermissionDenied("Tournament staff must belong to the same university.")


def _reason(reason):
    if not (reason or "").strip():
        raise ValidationError("An audit reason is required.")
    return reason.strip()


def scoped_tournament(user, pk, *, allow_suspended=False):
    if allow_suspended:
        from accounts.account_state import DELETED
        if not user.is_active or get_account_state(user) == DELETED:
            raise PermissionDenied("An existing account is required.")
    else:
        require_active(user)
    tournament = Tournament.objects.filter(pk=pk, university_id=university_id_for(user)).exclude(state="draft").first()
    if tournament is None:
        raise NotFound("Tournament not found.")
    return tournament


@transaction.atomic
def create_tournament(*, actor, university, course, name, kind, starts_at, ends_at, blueprint, question_ids, reason, minimum_submission_seconds=None):
    staff(actor, university.pk, "manage_official_tournament")
    reason = _reason(reason)
    if not university.is_active or course.level.department.faculty.university_id != university.pk:
        raise ValidationError("A course in the target university is required.")
    if kind not in ("weekly_subject", "monthly_final") or not (name or "").strip():
        raise ValidationError("A named weekly subject or monthly final is required.")
    if timezone.is_naive(starts_at) or timezone.is_naive(ends_at) or starts_at <= timezone.now() or ends_at-starts_at < timedelta(seconds=1200):
        raise ValidationError("Schedule an aware future window allowing the full official duration.")
    if not isinstance(blueprint, dict) or not blueprint or any(not isinstance(k, str) or not k.strip() or len(k)>30 or type(v) is not int or v<1 for k,v in blueprint.items()) or sum(blueprint.values()) != 20:
        raise ValidationError("Explicit comparable authored difficulty groups must total 20 questions.")
    if not isinstance(question_ids, list) or not question_ids or any(type(value) is not int or value < 1 for value in question_ids) or len(set(question_ids)) != len(question_ids):
        raise ValidationError("A reviewed distinct question-bank selection is required.")
    if minimum_submission_seconds is not None and (type(minimum_submission_seconds) is not int or not 0 < minimum_submission_seconds < 1200):
        raise ValidationError("Anomaly threshold must be explicitly authored inside the duration.")
    config = {**deepcopy(V1_RULES), "blueprint": dict(blueprint), "question_ids": question_ids,
              "minimum_submission_seconds": minimum_submission_seconds}
    row = Tournament.objects.create(university=university, course=course, name=name.strip(), kind=kind,
        starts_at=starts_at, ends_at=ends_at, config=config)
    log_audit(actor=actor, action="tournament.draft", target_type="Tournament", target_id=row.pk, reason=reason,
        after={"university_id": university.pk, "course_id": course.pk, "rules": V1_RULES, "blueprint": blueprint})
    return row


@transaction.atomic
def publish_tournament(*, tournament_id, actor, reason):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    staff(actor, row.university_id, "manage_official_tournament")
    reason = _reason(reason)
    if row.state != "draft":
        return row
    if timezone.now() >= row.starts_at or any(row.config.get(key) != value for key,value in V1_RULES.items()):
        raise ConflictError("Only an unchanged future v1 draft can publish.")
    questions = list(question_pool_for_university(row.university_id, row.course_id).filter(pk__in=row.config["question_ids"]).distinct().prefetch_related("options"))
    if {q.pk for q in questions} != set(row.config["question_ids"]):
        raise ConflictError("Every selected question must remain rights-cleared and published in the tournament course.")
    rng = random.Random(secrets.token_hex(32))
    bank, counts = [], {}
    for question in questions:
        snapshot = _question_snapshot(question, rng)
        if snapshot is None or question.difficulty not in row.config["blueprint"]:
            raise ConflictError("Every question requires valid objective content and an authored comparable group.")
        snapshot["marks"] = "1"
        bank.append(TournamentQuestion(tournament=row, question=question, difficulty=question.difficulty, snapshot=snapshot))
        counts[question.difficulty] = counts.get(question.difficulty, 0)+1
    if any(counts.get(group,0) < count for group,count in row.config["blueprint"].items()):
        raise ConflictError("Reviewed groups do not contain enough distinct questions.")
    TournamentQuestion.objects.bulk_create(bank)
    row.state, row.published_at, row.published_by = "published", timezone.now(), actor
    row.save(update_fields=["state", "published_at", "published_by"])
    log_audit(actor=actor, action="tournament.publish", target_type="Tournament", target_id=row.pk, reason=reason,
        after={"question_count": 20, "bank_size": len(bank)})
    return row


@transaction.atomic
def approve_accommodation(*, tournament_id, user, extra_seconds, actor, reason):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    staff(actor, row.university_id, "manage_official_tournament")
    reason = _reason(reason)
    if timezone.now() >= row.starts_at or type(extra_seconds) is not int or not 0 < extra_seconds <= 2147482447 or university_id_for(user) != row.university_id:
        raise ConflictError("Approve bounded same-university accommodations before the tournament begins.")
    previous = TournamentAccommodation.objects.filter(tournament=row, user=user).first()
    if previous:
        if previous.extra_seconds != extra_seconds:
            raise ConflictError("Accommodation settings are frozen; conflicting retries are rejected.")
        return previous
    accommodation = TournamentAccommodation.objects.create(tournament=row, user=user, extra_seconds=extra_seconds, reviewer=actor, reason=reason)
    log_audit(actor=actor, action="tournament.accommodation", target_type="TournamentAccommodation", target_id=accommodation.pk,
        reason=reason, after={"user_id": user.pk, "extra_seconds": extra_seconds})
    return accommodation


@transaction.atomic
def enter_tournament(*, student, tournament_id):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    student = get_user_model().objects.select_for_update().get(pk=student.pk)
    if not is_enabled("tournaments_v1", student):
        raise NotFound("Official tournaments are unavailable.")
    scoped_tournament(student, row.pk)
    existing = TournamentEntry.objects.filter(tournament=row, user=student).select_related("session").first()
    if existing:
        return existing
    if row.state != "published" or eligibility(student) != "eligible":
        raise PermissionDenied("An eligible verified student and an open published tournament are required.")
    accommodation = TournamentAccommodation.objects.filter(tournament=row, user=student).first()
    duration = 1200+(accommodation.extra_seconds if accommodation else 0)
    now = timezone.now()
    if not row.starts_at <= now or now+timedelta(seconds=duration) > row.ends_at:
        raise ConflictError("A new entry must fit its full approved duration inside the organizer window.")
    available = set(question_pool_for_university(row.university_id, row.course_id).filter(pk__in=row.bank.values("question_id")).values_list("pk", flat=True))
    seed = secrets.token_hex(32)
    rng = random.Random(seed)
    selected = []
    for group,count in row.config["blueprint"].items():
        candidates = list(row.bank.filter(difficulty=group, question_id__in=available).select_related("question").order_by("pk"))
        if len(candidates)<count:
            raise ConflictError("Reviewed question availability changed; no partial official attempt is issued.")
        selected.extend(rng.sample(candidates, count))
    rng.shuffle(selected)
    issued = []
    for bank in selected:
        snapshot = deepcopy(bank.snapshot)
        rng.shuffle(snapshot["options"])
        issued.append((bank.question, snapshot))
    config = {"mode": "competitive", "format": "objective", "question_count": 20, "course_id": row.course_id,
              "time_limit_seconds": duration, "tournament_id": row.pk}
    session = create_issued_session(student=student, university_id=row.university_id, config=config, issued=issued, seed=seed, now=now)
    entry = TournamentEntry.objects.create(tournament=row, user=student, session=session)
    log_audit(actor=student, action="tournament.enter", target_type="TournamentEntry", target_id=entry.pk,
        reason="One verified official ranked attempt issued", after={"tournament_id": row.pk})
    return entry


@transaction.atomic
def submit_entry(*, student, tournament_id, data):
    from .past_questions_competitive import _submit_timed_competitive
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    student = get_user_model().objects.select_for_update().get(pk=student.pk)
    scoped_tournament(student, row.pk)
    entry = TournamentEntry.objects.filter(tournament=row, user=student).select_related("session").first()
    if entry is None:
        raise NotFound("Official attempt not found.")
    if entry.session.status == "submitted":
        EmptyInput(data=data).is_valid(raise_exception=True)
        return entry.session
    session = _submit_timed_competitive(student=student, session_id=entry.session_id, data=data)
    if session.status != "submitted":
        return session
    complete = session.result["answered_count"] == 20
    session.result.update(is_official=False, tournament_id=row.pk, completion_eligible=complete,
        integrity_status="pending", xp={"status": "awaiting_finalization", "entry_id": None, "amount": 0})
    session.save(update_fields=["result"])
    threshold = row.config.get("minimum_submission_seconds")
    if threshold is not None and (session.submitted_at-session.started_at).total_seconds() < threshold:
        TournamentAnomaly.objects.get_or_create(entry=entry, code="authored_fast_submission",
            defaults={"evidence": {"threshold_seconds": threshold, "elapsed_seconds": int((session.submitted_at-session.started_at).total_seconds())}})
    if eligibility(student) != "eligible":
        TournamentAnomaly.objects.get_or_create(entry=entry, code="verification_changed", defaults={"evidence": {"verification_eligible": False}})
    return session


def integrity_status(entry):
    review = entry.integrity_reviews.order_by("-created_at", "-pk").first()
    anomaly = entry.anomalies.order_by("-created_at", "-pk").first()
    if review is None or (anomaly and anomaly.pk > review.reviewed_anomaly_id) or (entry.session.submitted_at and review.created_at < entry.session.submitted_at):
        return "pending"
    return review.verdict


@transaction.atomic
def review_integrity(*, entry_id, actor, verdict, reason):
    entry_ref = TournamentEntry.objects.get(pk=entry_id)
    row = Tournament.objects.select_for_update().get(pk=entry_ref.tournament_id)
    staff(actor, row.university_id, "review_tournament_integrity")
    reason = _reason(reason)
    if verdict not in ("pending", "cleared", "confirmed"):
        raise ValidationError("Unsupported integrity verdict.")
    if verdict == "cleared" and entry_ref.session.status != "submitted":
        raise ConflictError("A review cannot clear answers that have not been submitted.")
    anomaly = entry_ref.anomalies.order_by("-pk").first()
    review = TournamentIntegrityReview.objects.create(entry=entry_ref, reviewer=actor, verdict=verdict, reason=reason,
        reviewed_anomaly_id=anomaly.pk if anomaly else 0)
    log_audit(actor=actor, action="tournament.integrity.review", target_type="TournamentEntry", target_id=entry_id,
        reason=reason, after={"verdict": verdict})
    return review


def score_for(entry):
    correction = entry.score_corrections.order_by("-created_at", "-pk").first()
    return correction.corrected_score if correction else int(Decimal(entry.session.result["score"]))


def rankings(row):
    entries = []
    pending = False
    for entry in row.entries.select_related("user", "session").order_by("pk"):
        state = integrity_status(entry)
        if entry.session.status != "submitted":
            if state == "pending" and (entry.anomalies.exists() or entry.integrity_reviews.exists()):
                pending = True
            continue
        if state == "pending":
            pending = True
            continue
        if state != "cleared" or eligibility(entry.user) != "eligible":
            continue
        entries.append({"entry_id": entry.pk, "user_id": entry.user_id, "score": score_for(entry),
            "completion_eligible": bool(entry.session.result.get("completion_eligible"))})
    entries.sort(key=lambda entry: (-entry["score"], entry["user_id"]))
    last, rank = None, 0
    for position, entry in enumerate(entries, 1):
        if entry["score"] != last:
            rank, last = position, entry["score"]
        entry.update(rank=rank, position=position)
    return entries, pending


def _notify_result(row, version):
    from notifications.inbox import create_notification
    for entry in row.entries.select_related("user"):
        create_notification(user=entry.user, category="competition", title="Tournament results updated",
            message="Your tournament has a new reviewed result version. Check the published results and appeal deadline.",
            key=f"tournament-result:{version.pk}:{entry.user_id}", deep_link=f"/tournaments/{row.pk}")


@transaction.atomic
def publish_provisional(*, tournament_id, actor, reason):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    staff(actor, row.university_id, "review_tournament_integrity")
    reason = _reason(reason)
    if row.state not in ("published", "provisional") or timezone.now() < row.ends_at:
        raise ConflictError("Provisional publication requires tournament closure.")
    entries, pending = rankings(row)
    if pending:
        raise ConflictError("Resolve outstanding integrity reviews before publication.")
    previous = row.results.order_by("-version").first()
    if previous and previous.entries == entries:
        return previous
    # A changed provisional publication provides a full 72-hour window for
    # that published version; unchanged retries never restart the window.
    version = TournamentResultVersion.objects.create(tournament=row, version=previous.version+1 if previous else 1,
        phase="provisional", entries=entries, reviewer=actor, reason=reason, appeal_deadline=timezone.now()+timedelta(hours=72))
    row.state = "provisional"
    row.save(update_fields=["state"])
    log_audit(actor=actor, action="tournament.provisional.publish", target_type="TournamentResultVersion", target_id=version.pk,
        reason=reason, after={"entry_count": len(entries), "appeal_deadline": version.appeal_deadline.isoformat()})
    _notify_result(row, version)
    return version


@transaction.atomic
def submit_appeal(*, student, tournament_id, message):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    scoped_tournament(student, row.pk, allow_suspended=True)
    latest = row.results.order_by("-version").first()
    if row.state != "provisional" or latest is None or timezone.now() >= latest.appeal_deadline:
        raise ConflictError("The published 72-hour appeal window is closed.")
    entry = TournamentEntry.objects.filter(tournament=row, user=student).first()
    if not entry:
        raise NotFound("Your tournament entry was not found.")
    if not (message or "").strip() or len(message)>2000:
        raise ValidationError("A bounded private appeal message is required.")
    appeal = TournamentAppeal.objects.create(entry=entry, result=latest, message=message.strip())
    log_audit(actor=student, action="tournament.appeal.submit", target_type="TournamentAppeal", target_id=appeal.pk,
        reason="Student submitted a private tournament appeal", after={"result_version": latest.version})
    return appeal


@transaction.atomic
def correct_score(*, entry_id, corrected_score, actor, reason, appeal=None):
    entry = TournamentEntry.objects.select_related("session").get(pk=entry_id)
    row = Tournament.objects.select_for_update().get(pk=entry.tournament_id)
    staff(actor, row.university_id, "correct_tournament_results")
    reason = _reason(reason)
    if entry.session.status != "submitted" or type(corrected_score) is not int or not 0 <= corrected_score <= 20:
        raise ValidationError("A reviewed submitted objective score from 0 to 20 is required.")
    old = score_for(entry)
    if old == corrected_score:
        return entry.score_corrections.order_by("-created_at", "-pk").first()
    correction = TournamentScoreCorrection.objects.create(entry=entry, original_score=old, corrected_score=corrected_score,
        reviewer=actor, reason=reason, appeal=appeal)
    log_audit(actor=actor, action="tournament.score.correct", target_type="TournamentScoreCorrection", target_id=correction.pk,
        reason=reason, before={"score": old}, after={"score": corrected_score, "entry_id": entry.pk})
    return correction


@transaction.atomic
def resolve_appeal(*, appeal_id, actor, outcome, reason, corrected_score=None):
    appeal = TournamentAppeal.objects.select_related("entry").get(pk=appeal_id)
    row = Tournament.objects.select_for_update().get(pk=appeal.entry.tournament_id)
    staff(actor, row.university_id, "review_tournament_integrity")
    reason = _reason(reason)
    appeal = TournamentAppeal.objects.select_for_update().get(pk=appeal.pk)
    if appeal.state == "resolved":
        if appeal.outcome != outcome:
            raise ConflictError("An appeal outcome is already recorded; use an authorized new correction.")
        return appeal
    if outcome not in ("upheld", "rejected") or (outcome == "rejected" and corrected_score is not None):
        raise ValidationError("A supported reviewed appeal outcome is required.")
    if corrected_score is not None:
        correct_score(entry_id=appeal.entry_id, corrected_score=corrected_score, actor=actor, reason=reason, appeal=appeal)
    appeal.state, appeal.outcome, appeal.reviewer, appeal.review_reason, appeal.reviewed_at = "resolved", outcome, actor, reason, timezone.now()
    appeal.save(update_fields=["state", "outcome", "reviewer", "review_reason", "reviewed_at"])
    log_audit(actor=actor, action="tournament.appeal.resolve", target_type="TournamentAppeal", target_id=appeal.pk,
        reason=reason, after={"outcome": outcome})
    return appeal


@transaction.atomic
def finalize_tournament(*, tournament_id, actor, reason):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    staff(actor, row.university_id, "review_tournament_integrity")
    reason = _reason(reason)
    latest = row.results.order_by("-version").first()
    if row.state == "finalized":
        return latest
    if row.state != "provisional" or latest is None or timezone.now() < latest.appeal_deadline or TournamentAppeal.objects.filter(entry__tournament=row, state="pending").exists():
        raise ConflictError("Finalization waits for the appeal window and every pending review/appeal.")
    entries, pending = rankings(row)
    if pending or entries != latest.entries:
        raise ConflictError("Publish reviewed changed standings and allow their appeal window before finalization.")
    version = TournamentResultVersion.objects.create(tournament=row, version=latest.version+1, phase="finalized", entries=entries,
        reviewer=actor, reason=reason, appeal_deadline=latest.appeal_deadline)
    row.state, row.finalized_at = "finalized", timezone.now()
    row.save(update_fields=["state", "finalized_at"])
    log_audit(actor=actor, action="tournament.finalize", target_type="TournamentResultVersion", target_id=version.pk,
        reason=reason, after={"entry_count": len(entries)})
    _notify_result(row, version)
    return version


@transaction.atomic
def publish_final_correction(*, tournament_id, actor, reason):
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    staff(actor, row.university_id, "correct_tournament_results")
    reason = _reason(reason)
    latest = row.results.order_by("-version").first()
    if row.state != "finalized" or latest is None or latest.phase != "finalized":
        raise ConflictError("Exceptional final correction requires a finalized result.")
    entries, pending = rankings(row)
    if pending or TournamentAppeal.objects.filter(entry__tournament=row, state="pending").exists():
        raise ConflictError("Resolve relevant investigations and appeals before a final correction.")
    if entries == latest.entries:
        return latest
    version = TournamentResultVersion.objects.create(tournament=row, version=latest.version+1, phase="finalized",
        entries=entries, reviewer=actor, reason=reason, appeal_deadline=latest.appeal_deadline)
    log_audit(actor=actor, action="tournament.final.correct", target_type="TournamentResultVersion", target_id=version.pk,
        reason=reason, before={"version": latest.version}, after={"version": version.version})
    _notify_result(row, version)
    return version


@transaction.atomic
def settle_rewards(*, tournament_id, actor, reason):
    from xp.services import settle_tournament_reward
    row = Tournament.objects.select_for_update().get(pk=tournament_id)
    staff(actor, row.university_id, "settle_tournament_rewards")
    reason = _reason(reason)
    from common.models import FeatureFlag
    if not FeatureFlag.objects.filter(name="official_tournament_rewards_v1", enabled=True).exists():
        raise ConflictError("Official tournament rewards remain disabled.")
    result = row.results.order_by("-version").first()
    if row.state != "finalized" or result is None or result.phase != "finalized":
        raise ConflictError("Only finalized official results can settle rewards.")
    counts = {"applied": 0, "pending_balance": 0, "pending_eligibility": 0, "pending_integrity": 0, "skipped_rollout": 0}
    for entry in row.entries.select_related("user").order_by("user_id"):
        if not is_enabled("official_tournament_rewards_v1", entry.user):
            counts["skipped_rollout"] += 2
            continue
        for action in ("completion", "placement"):
            settlement = settle_tournament_reward(entry=entry, result=result, action=action, actor=actor, reason=reason)
            counts[settlement.status] += 1
        from rewards.earning import tournament_reward
        tournament_reward(entry=entry, result=result, actor=actor, why=reason)
    log_audit(actor=actor, action="tournament.rewards.settle", target_type="TournamentResultVersion", target_id=result.pk,
        reason=reason, after=counts)
    return counts


def expected_reward(tournament, entry_id, result, action):
    if action not in ("completion", "placement"):
        raise ValueError("Unknown tournament reward action.")
    standing = next((row for row in result.entries if row["entry_id"] == entry_id), None) if result else None
    if not standing:
        return 0
    if action == "completion":
        return tournament.config["completion_xp"] if standing["completion_eligible"] else 0
    return tournament.config["placement_xp"].get(str(standing["rank"]), 0)
