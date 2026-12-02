from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from accounts.account_state import ACTIVE, SUSPENDED, get_account_state, set_account_state
from accounts.models import UserProfile
from cbt.models import PastQuestionsSession
from common.services import log_audit
from .models import Report, ModerationAction, HiddenContent, Appeal, AppealOutcome
from .services import eligible_news, university_id_for


def require_moderator(actor, permission="news.moderate_content"):
    if not actor or not actor.is_active or not actor.is_staff or get_account_state(actor) != ACTIVE or not actor.has_perm(permission):
        raise PermissionDenied("The assigned moderation permission is required.")


def scoped_profiles(university):
    return UserProfile.objects.filter(Q(department__faculty__university_id=university) | Q(department=None, faculty__university_id=university))


def create_report(user, data):
    from events.services import available_events
    from quests.services import available_quests
    kind, key = data["target_type"], data["target_id"]
    if kind == "profile":
        from accounts.social import target_for, can_view, require_social
        require_social(user)
        if not key.isdecimal():
            raise ValidationError({"target_id": ["A valid student ID is required."]})
        target = target_for(user, int(key))
        if not can_view(user, target, "discoverability"):
            raise NotFound("Reportable target not found.")
        kind = "user"
    university = university_id_for(user)
    if kind in {"room", "room_member"}:
        from classrooms.models import ClassroomMember
        from classrooms.services import room_for
        if not key.isdecimal():
            raise ValidationError({"target_id": ["A valid room or membership ID is required."]})
        if kind == "room_member":
            member = ClassroomMember.objects.filter(pk=int(key), state="active").first()
            if member is None:
                raise NotFound("Reportable target not found.")
            room_for(user, member.room_id)
            kind, key = "user", str(member.user_id)
        else:
            room_for(user, int(key))
            row = Report.objects.create(reporter=user, university_id=university, category=data["category"],
                target_type="room", target_id=key, description=data["description"])
            log_audit(actor=user, action="moderation.report", target_type="Report", target_id=row.pk, reason="Student reported accessible room")
            return row
    if kind in {"news", "event", "quest", "user"}:
        if not key.isdecimal():
            raise ValidationError({"target_id": ["A valid target ID is required."]})
        sources = {"news": eligible_news(user), "event": available_events(user), "quest": available_quests(user), "user": scoped_profiles(university).exclude(user__is_active=False)}
        source = sources[kind]
        valid = source.filter(user_id=int(key)).exists() if kind == "user" and university is not None else source.filter(pk=int(key)).exists() if kind != "user" else False
    elif kind == "session":
        import uuid
        try:
            key = str(uuid.UUID(key))
        except ValueError:
            raise ValidationError({"target_id": ["A valid owned session UUID is required."]})
        valid = PastQuestionsSession.objects.filter(pk=key, student=user).exists()
    else:
        raise ValidationError({"target_type": ["This surface is not available for reporting yet."]})
    if not valid:
        raise NotFound("Reportable target not found.")
    row = Report.objects.create(reporter=user, university_id=university, category=data["category"], target_type=kind, target_id=key, description=data["description"])
    log_audit(actor=user, action="moderation.report", target_type="Report", target_id=row.pk, reason="Student submitted a report")
    return row


def moderate(report_id, *, actor, action, reason, public_message=""):
    require_moderator(actor)
    if not reason or not reason.strip():
        raise ValidationError({"reason": ["A reason is required."]})
    if action == "suspend_feature":
        raise ValidationError({"action": ["Feature scopes and reinstatement policy require approval."]})
    if action == "warn" and not public_message.strip():
        raise ValidationError({"public_message": ["An explicit public warning is required; private case reasons are not forwarded."]})
    with transaction.atomic():
        report = Report.objects.select_for_update().filter(pk=report_id).first()
        if report is None:
            raise NotFound("Report not found.")
        subject = None
        if action in {"warn", "suspend_account"}:
            if report.target_type != "user" or report.university_id is None or not scoped_profiles(report.university_id).filter(user_id=report.target_id).exists():
                raise ValidationError("Account actions require a user report in the case university.")
            subject = get_user_model().objects.get(pk=report.target_id)
        elif action == "hide" and report.target_type not in {"news", "event", "quest", "room"}:
            raise ValidationError("Only authored content can be hidden.")
        elif action not in {"hide", "dismiss"}:
            raise ValidationError("Unknown moderation action.")
        row = ModerationAction.objects.create(report=report, actor=actor, subject=subject, action=action, reason=reason.strip(), public_message=public_message)
        if action == "warn":
            from notifications.inbox import create_notification
            from common.jobs import enqueue
            notice = create_notification(user=subject, category="security", title="Account warning", message=public_message, key=f"moderation:warn:{row.pk}", security=True)
            enqueue("push", f"push:{notice.pk}", {"notification_id": notice.pk})
        if action == "hide":
            HiddenContent.objects.get_or_create(kind=report.target_type, object_id=int(report.target_id), defaults={"action": row})
        if action == "suspend_account":
            set_account_state(subject, SUSPENDED, actor=actor, reason=reason)
        report.state = "resolved"
        report.save(update_fields=["state"])
        log_audit(actor=actor, action="moderation."+action, target_type="Report", target_id=report.pk, reason=reason, after={"action_id": row.pk, "subject_id": subject.pk if subject else None})
        return row


def appeal(user, action_id, message):
    action = ModerationAction.objects.filter(pk=action_id, subject=user).first()
    if action is None:
        raise NotFound("Owned moderation action not found.")
    row = Appeal.objects.create(user=user, action=action, message=message)
    log_audit(actor=user, action="moderation.appeal", target_type="Appeal", target_id=row.pk, reason="Account owner appealed a moderation action")
    return row


def decide_appeal(pk, actor, outcome, reason):
    require_moderator(actor)
    if not outcome.strip() or not reason.strip():
        raise ValidationError("Outcome and reason are required.")
    with transaction.atomic():
        row = Appeal.objects.select_for_update().filter(pk=pk).first()
        if row is None:
            raise NotFound("Appeal not found.")
        if AppealOutcome.objects.filter(appeal=row).exists():
            raise ValidationError("This appeal already has an immutable outcome.")
        result = AppealOutcome.objects.create(appeal=row, actor=actor, outcome=outcome, reason=reason)
        log_audit(actor=actor, action="moderation.appeal_outcome", target_type="Appeal", target_id=row.pk, reason=reason, after={"outcome": outcome})
        return result
