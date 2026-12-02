"""Private immutable eligibility transitions for reproducible weekly snapshots."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from accounts.models import AccountStatus, StudentVerification, VerificationIdentityClaim, StudentEligibilityEvent, UserProfile


def record_eligibility(user, source):
    from accounts.student_verification import eligibility
    row = StudentVerification.objects.filter(user=user).first()
    if row is None:
        return
    configured = len(getattr(settings, "STUDENT_VERIFICATION_HASH_KEY", "")) >= 32
    eligible = configured and eligibility(user) == "eligible"
    previous = StudentEligibilityEvent.objects.filter(user=user).order_by("-created_at", "-pk").first()
    if previous and previous.eligible == eligible and previous.university_id == row.university_id:
        return
    StudentEligibilityEvent.objects.create(user=user, university_id=row.university_id, eligible=eligible, source=source)


@receiver(post_save, sender=StudentVerification)
def verification_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        record_eligibility(get_user_model().objects.get(pk=instance.user_id), "verification")


@receiver(post_save, sender=VerificationIdentityClaim)
def identity_claimed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    users = get_user_model().objects.filter(verificationidentityclaim__university_id=instance.university_id,
        verificationidentityclaim__fingerprint=instance.fingerprint).distinct()
    for user in users:
        record_eligibility(user, "identity_claim")


@receiver(pre_save, sender=get_user_model())
def previous_identity(sender, instance, raw=False, **kwargs):
    if not raw and instance.pk:
        instance._verification_before = sender.objects.filter(pk=instance.pk).values("email", "is_active").first()


@receiver(post_save, sender=get_user_model())
def account_identity_changed(sender, instance, raw=False, created=False, **kwargs):
    previous = getattr(instance, "_verification_before", None)
    if created and previous is None:
        previous = {"email": "", "is_active": False}
    if raw or previous is None or (previous["email"] == instance.email and previous["is_active"] == instance.is_active):
        return
    from django.db.models import Q
    from django.db.models.functions import Lower, Trim
    affected = sender.objects.annotate(email_normalized=Lower(Trim("email"))).filter(
        Q(pk=instance.pk) | Q(email_normalized__in=[previous["email"].strip().lower(), instance.email.strip().lower()]))
    for user in affected:
        record_eligibility(user, "account_identity")


@receiver(post_save, sender=AccountStatus)
def account_status_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        record_eligibility(get_user_model().objects.get(pk=instance.user_id), "account_status")


@receiver(post_save, sender=UserProfile)
def profile_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        record_eligibility(get_user_model().objects.get(pk=instance.user_id), "profile")
