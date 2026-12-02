from django.db import models, transaction
from rest_framework.exceptions import NotFound, ValidationError
from common.exceptions import ConflictError
from common.services import log_audit
from xp.models import XPQuarantine, XPLedgerEntry
from .models import QuarantineReview
from .moderation import require_moderator


def review_quarantine(pk, *, actor, outcome, reason):
    require_moderator(actor, "news.review_quarantine")
    if outcome not in {"clear", "confirm"} or not reason or not reason.strip():
        raise ValidationError("An explicit review outcome and reason are required.")
    with transaction.atomic():
        entry_id = XPQuarantine.objects.filter(pk=pk).values_list("entry_id", flat=True).first()
        if entry_id is None:
            raise NotFound("Quarantine case not found.")
        # Match the original quarantine service's entry-before-case order.
        XPLedgerEntry.objects.select_for_update().get(pk=entry_id)
        case = XPQuarantine.objects.select_for_update().get(pk=pk)
        _validate_tournament_hold(case, actor, outcome)
        existing = QuarantineReview.objects.filter(quarantine=case).first()
        if existing:
            if existing.outcome != outcome:
                raise ConflictError("The case already has an immutable review; appeal/re-review policy is separate.")
            return existing
        if case.state != XPQuarantine.STATE_QUARANTINED:
            raise ConflictError("This case is not an open quarantine.")
        review = QuarantineReview.objects.create(quarantine=case, actor=actor, outcome=outcome, reason=reason.strip())
        if outcome == "clear":
            # The sole guarded lifecycle transition bypasses the generic
            # append-only manager, in the same transaction as evidence/audit.
            models.QuerySet(model=XPQuarantine, using=case._state.db).filter(pk=pk, state=XPQuarantine.STATE_QUARANTINED).update(state=XPQuarantine.STATE_CLEARED)
        log_audit(actor=actor, action="xp.quarantine_"+outcome, target_type="XPQuarantine", target_id=pk, reason=reason, after={"review_id": review.pk, "entry_id": entry_id})
        return review


def _validate_tournament_hold(case, actor, outcome):
    from cbt.models import TournamentRewardHold, TournamentRewardMovement
    from cbt.tournaments import staff
    from django.db.models import Sum
    movement = TournamentRewardMovement.objects.select_related("entry__tournament").filter(ledger_entry_id=case.entry_id).first()
    if movement is None:
        return
    entry, tournament = movement.entry, movement.entry.tournament
    staff(actor, tournament.university_id, "settle_tournament_rewards")
    if outcome != "clear":
        return
    latest = tournament.results.order_by("-version").first()
    from cbt.tournaments import expected_reward, integrity_status
    action = movement.action
    desired = expected_reward(tournament, entry.pk, latest, action)
    if integrity_status(entry) != "cleared":
        raise ConflictError("Resolve the official integrity investigation before releasing a reward hold.")
    movements = TournamentRewardMovement.objects.filter(entry=entry, action=action).select_related("ledger_entry")
    net = movements.aggregate(total=Sum("ledger_entry__amount"))["total"] or 0
    scoring_after_clear = 0
    for movement in movements:
        ledger = movement.ledger_entry
        if ledger.kind == "award" and not ledger.quarantines.filter(state__in=XPQuarantine.EXCLUDING_STATES).exclude(pk=case.pk).exists():
            scoring_after_clear += ledger.amount
    if latest is None or latest.phase != "finalized" or net != desired or scoring_after_clear > desired:
        raise ConflictError("This historical reward hold cannot clear while it would contradict the latest finalized settlement.")


def rereview_quarantine(pk, *, actor, outcome, reason):
    from .models import QuarantineReReview
    from .services import university_id_for
    from accounts.models import StudentDepartmentHistory
    require_moderator(actor, "news.rereview_quarantine")
    require_moderator(actor, "news.review_quarantine")
    if outcome not in {"clear", "confirm"} or not (reason or "").strip():
        raise ValidationError("An explicit re-review outcome and reason are required.")
    with transaction.atomic():
        reference = XPQuarantine.objects.select_related("entry__user").filter(pk=pk).first()
        if reference is None:
            raise NotFound("Quarantine case not found.")
        XPLedgerEntry.objects.select_for_update().get(pk=reference.entry_id)
        case = XPQuarantine.objects.select_for_update().select_related("entry__user").get(pk=pk)
        if not actor.is_superuser:
            from cbt.models import TournamentEntry
            if case.entry.source_feature == "tournaments":
                entry = TournamentEntry.objects.filter(pk=case.entry.source_record_id).first()
                universe = entry.tournament.university_id if entry else None
            else:
                history = StudentDepartmentHistory.objects.filter(user_id=case.entry.user_id, effective_from__lte=case.entry.created_at).order_by("-effective_from", "-pk").first()
                universe = history.faculty.university_id if history and history.faculty_id and (history.effective_to is None or history.effective_to > case.entry.created_at) else None
            if universe is None or university_id_for(actor) != universe:
                raise NotFound("Quarantine case not found in your university.")
        _validate_tournament_hold(case, actor, outcome)
        original = QuarantineReview.objects.filter(quarantine=case).first()
        if original is None:
            raise ConflictError("Record the original review before a re-review.")
        previous = case.rereviews.order_by("-created_at", "-pk").first()
        if previous and previous.outcome == outcome:
            return previous
        if previous is None and original.outcome == outcome:
            return original
        if outcome == "confirm" and XPQuarantine.objects.filter(entry_id=case.entry_id, state=XPQuarantine.STATE_QUARANTINED).exclude(pk=case.pk).exists():
            raise ConflictError("Another open quarantine already owns this exclusion; review that case separately.")
        row = QuarantineReReview.objects.create(quarantine=case, actor=actor, outcome=outcome, reason=reason.strip())
        state = XPQuarantine.STATE_CLEARED if outcome == "clear" else XPQuarantine.STATE_QUARANTINED
        models.QuerySet(model=XPQuarantine, using=case._state.db).filter(pk=case.pk).update(state=state)
        log_audit(actor=actor, action="xp.quarantine.rereview", target_type="XPQuarantine", target_id=case.pk,
            reason=reason.strip(), before={"outcome": previous.outcome if previous else original.outcome},
            after={"outcome": outcome, "rereview_id": row.pk, "original_review_id": original.pk})
        return row
