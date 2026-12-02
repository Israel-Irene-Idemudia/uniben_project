from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import UserProfile
from common.services import log_audit
from .models import News, HiddenContent


def profile_for(user):
    if not user or not user.is_authenticated:
        return None
    return UserProfile.objects.select_related("faculty", "department__faculty").filter(user=user).first()


def university_id_for(user):
    profile = profile_for(user)
    if profile is None:
        return None
    return profile.department.faculty.university_id if profile.department_id else profile.faculty.university_id if profile.faculty_id else None


def eligible_news(user):
    now = timezone.now()
    qs = News.objects.filter(verification_state="verified", publish_at__lte=now, expires_at__gt=now).exclude(pk__in=HiddenContent.objects.filter(kind="news").values("object_id"))
    profile = profile_for(user)
    university = university_id_for(user)
    scope = Q(university_id=None, for_all=True)
    if university is not None:
        scope |= Q(university_id=university)
    qs = qs.filter(scope)
    if profile is None:
        return qs.filter(for_all=True)
    audience = Q(for_all=True) | (Q(faculty_id=None) | Q(faculty_id=profile.faculty_id)) & (Q(department_id=None) | Q(department_id=profile.department_id)) & (Q(level_id=None) | Q(level_id=profile.level_id))
    return qs.filter(audience).order_by("-publish_at", "-id")


def verify_news(item, *, actor, reason):
    if not actor or not actor.is_active or not actor.is_staff or not actor.has_perm("news.verify_news"):
        raise PermissionDenied("News verification permission is required.")
    if not reason or not reason.strip():
        raise ValidationError({"reason": ["An audit reason is required."]})
    with transaction.atomic():
        item = News.objects.select_for_update().get(pk=item.pk)
        item.verification_state = "verified"
        item.full_clean()
        item.save(update_fields=["verification_state", "updated_at"])
        log_audit(actor=actor, action="news.verify", target_type="News", target_id=item.pk, reason=reason)
        return item
