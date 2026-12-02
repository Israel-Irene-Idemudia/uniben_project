"""Consent-based social graph. Shared authorization hooks for rooms/presence."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import NotFound, ValidationError
from accounts.account_state import ACTIVE, get_account_state
from common.flags import is_enabled
from common.services import log_audit
from news.services import university_id_for
from .models import Friendship, Block, VisibilitySetting, UserProfile


def require_social(user):
    if not user.is_active or get_account_state(user) != ACTIVE or not is_enabled("friends", user):
        raise NotFound("Social feature unavailable.")


def peers(user):
    university = university_id_for(user)
    if university is None:
        return get_user_model().objects.none()
    ids = UserProfile.objects.filter(Q(department__faculty__university_id=university) |
                                    Q(department=None, faculty__university_id=university)).values("user_id")
    return get_user_model().objects.filter(pk__in=ids, is_active=True)


def blocked(a, b):
    return Block.objects.filter(Q(user=a, blocked=b) | Q(user=b, blocked=a)).exists()


def friendship(a, b):
    low, high = sorted((a.pk, b.pk))
    return Friendship.objects.filter(first_id=low, second_id=high).first()


def are_friends(a, b):
    row = friendship(a, b)
    return bool(row and row.state == "accepted" and not blocked(a, b))


def can_view(viewer, subject, field="profile"):
    if viewer.pk == subject.pk:
        return True
    if (not viewer.is_active or not subject.is_active or get_account_state(viewer) != ACTIVE
            or get_account_state(subject) != ACTIVE or not is_enabled("friends", viewer)
            or not is_enabled("friends", subject) or not peers(viewer).filter(pk=subject.pk).exists()
            or blocked(viewer, subject)):
        return False
    setting = VisibilitySetting.objects.filter(user=subject).first()
    audience = getattr(setting, field, "friends") if setting else "friends"
    return audience == "university" or audience == "friends" and are_friends(viewer, subject)


def target_for(user, pk):
    target = peers(user).filter(pk=pk).first()
    if target is None or target.pk == user.pk or get_account_state(target) != ACTIVE:
        raise NotFound("Student not found.")
    return target


@transaction.atomic
def transition(user, pk, action):
    require_social(user)
    target = target_for(user, pk)
    list(get_user_model().objects.select_for_update().filter(pk__in=[user.pk, target.pk]).order_by("pk"))
    row = friendship(user, target)
    if action == "block":
        Block.objects.get_or_create(user=user, blocked=target)
        if row:
            row.state = "removed"
            row.save(update_fields=["state", "updated_at"])
    elif action == "unblock":
        Block.objects.filter(user=user, blocked=target).delete()
    else:
        if blocked(user, target):
            raise NotFound("Student not found.")
        if action == "request":
            if not can_view(user, target, "discoverability"):
                raise NotFound("Student not found.")
            if row and row.state in {"pending", "accepted"}:
                raise ValidationError("A request or friendship already exists.")
            if row is None:
                row = Friendship(first_id=min(user.pk, target.pk), second_id=max(user.pk, target.pk))
            row.requester, row.state = user, "pending"
        elif action in {"accept", "decline", "cancel", "remove"}:
            required = "accepted" if action == "remove" else "pending"
            if row is None or row.state != required:
                raise NotFound("Relationship not found.")
            if action in {"accept", "decline"} and row.requester_id == user.pk or action == "cancel" and row.requester_id != user.pk:
                raise NotFound("Relationship not found.")
            row.state = {"accept": "accepted", "decline": "declined", "cancel": "cancelled", "remove": "removed"}[action]
        else:
            raise ValidationError("Unsupported social action.")
        row.save()
    log_audit(actor=user, action=f"social.{action}", target_type="User", target_id=target.pk,
              reason="Student explicitly changed social relationship")
    # Blocks never generate a notification, event, or response identifying a blocker.
    return {"status": "ok"}
