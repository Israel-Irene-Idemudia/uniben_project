"""Email ownership plus explicit university-administrator affiliation review."""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.db.models.functions import Lower, Trim
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.account_state import ACTIVE, get_account_state
from accounts.models import EmailVerificationChallenge, StudentVerification, VerificationIdentityClaim
from common.services import log_audit
from core.models import University
from news.services import university_id_for


def fingerprint(kind, value):
    key = getattr(settings, "STUDENT_VERIFICATION_HASH_KEY", "")
    if len(key) < 32:
        raise ValidationError("Student verification is not configured.")
    return salted_hmac("student-verification-v1:"+kind, value.strip().lower(), secret=key, algorithm="sha256").hexdigest()


def _active(user):
    if not user.is_active or get_account_state(user) != ACTIVE:
        raise PermissionDenied("An active student account is required.")


def _reviewer(actor, university_id):
    if not actor or not actor.is_active or get_account_state(actor) != ACTIVE or not actor.has_perm("accounts.verify_student_affiliation"):
        raise PermissionDenied("University verification permission required.")
    if not actor.is_superuser and university_id_for(actor) != university_id:
        raise PermissionDenied("Reviewers must belong to the same university.")


def duplicate_email(user):
    email = (user.email or "").strip().lower()
    return bool(email) and get_user_model().objects.annotate(canonical_email=Lower(Trim("email"))).filter(canonical_email=email).exclude(pk=user.pk).exists()


def request_email_verification(user):
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().get(pk=user.pk)
        _active(user)
        if not user.email:
            raise ValidationError("A current account email is required.")
        email_hash = fingerprint("email", user.email)
        latest = EmailVerificationChallenge.objects.filter(user=user).order_by("-created_at").first()
        if latest and timezone.now()-latest.created_at < timedelta(seconds=60):
            raise ValidationError("Wait before requesting another verification email.")
        token = secrets.token_urlsafe(32)
        EmailVerificationChallenge.objects.filter(user=user, used_at=None).update(used_at=timezone.now())
        EmailVerificationChallenge.objects.create(user=user, email_fingerprint=email_hash,
            token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=timezone.now()+timedelta(minutes=15))
        send_mail("Verify your SKHOLAR World email", "Your one-time verification token (valid 15 minutes): "+token,
                  settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
        log_audit(actor=user, action="student.email_verification.request", target_type="User", target_id=user.pk,
                  reason="Student requested email ownership verification")


def confirm_email_verification(user, token):
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().get(pk=user.pk)
        _active(user)
        challenge = EmailVerificationChallenge.objects.select_for_update().filter(
            user=user, token_hash=hashlib.sha256(token.encode()).hexdigest(), used_at=None, expires_at__gt=timezone.now()).first()
        if not challenge or challenge.email_fingerprint != fingerprint("email", user.email):
            raise ValidationError("Invalid or expired verification token.")
        row, _ = StudentVerification.objects.get_or_create(user=user)
        row.email_fingerprint = challenge.email_fingerprint
        row.email_verified_at = timezone.now()
        row.save(update_fields=["email_fingerprint", "email_verified_at", "updated_at"])
        challenge.used_at = timezone.now()
        challenge.save(update_fields=["used_at"])
        log_audit(actor=user, action="student.email_verification.confirm", target_type="User", target_id=user.pk,
                  reason="Student proved current email ownership")
        from xp.services import claim_student_rewards
        claim_student_rewards(user, welcome_only=True)
        return row


def review_affiliation(*, user, actor, university_id, action, reason, method=None, identity_reference=None):
    _reviewer(actor, university_id)
    if not (reason or "").strip():
        raise ValidationError("A non-sensitive review reason is required.")
    with transaction.atomic():
        University.objects.select_for_update().get(pk=university_id, is_active=True)
        user = get_user_model().objects.select_for_update().get(pk=user.pk)
        if university_id_for(user) != university_id:
            raise PermissionDenied("Profile and reviewed university must match.")
        row, _ = StudentVerification.objects.get_or_create(user=user)
        before = {"affiliation_active": row.affiliation_active, "reward_hold": row.reward_hold}
        if action == "approve":
            _active(user)
            if method not in ("validated_student_id", "manual") or not (identity_reference or "").strip():
                raise ValidationError("Validated student ID or manual approval with a stable registrar identity reference is required.")
            identity_hash = fingerprint("identity:"+str(university_id), identity_reference)
            VerificationIdentityClaim.objects.get_or_create(user=user, university_id=university_id, fingerprint=identity_hash)
            duplicate = VerificationIdentityClaim.objects.filter(university_id=university_id, fingerprint=identity_hash).exclude(user=user).exists()
            row.university_id = university_id
            row.identity_fingerprint = identity_hash
            row.affiliation_active = not duplicate
            row.reward_hold = row.reward_hold or duplicate
            row.method, row.approved_by, row.approved_at = method, actor, timezone.now()
        elif action == "revoke":
            row.affiliation_active = False
        elif action == "hold":
            row.reward_hold = True
        elif action == "release":
            row.reward_hold = False
        else:
            raise ValidationError("Unsupported verification action.")
        row.save()
        log_audit(actor=actor, action="student.affiliation."+action, target_type="User", target_id=user.pk,
            reason=reason.strip(), before=before,
            after={"university_id": university_id, "affiliation_active": row.affiliation_active, "reward_hold": row.reward_hold, "method": row.method})
        if action == "approve":
            from xp.services import claim_student_rewards
            claim_student_rewards(user, welcome_only=True)
        return row


def eligibility(user):
    if not user.is_active or get_account_state(user) != ACTIVE:
        return "inactive"
    row = StudentVerification.objects.filter(user=user).select_related("university").first()
    if not row or not row.email_verified_at or row.email_fingerprint != fingerprint("email", user.email):
        return "email_unverified"
    if not row.affiliation_active or not row.university_id or not row.university.is_active or university_id_for(user) != row.university_id:
        return "affiliation_unverified"
    if row.reward_hold:
        return "review_hold"
    if duplicate_email(user) or VerificationIdentityClaim.objects.filter(university_id=row.university_id, fingerprint=row.identity_fingerprint).exclude(user=user).exists():
        return "duplicate_identity"
    return "eligible"


def verification_status(user):
    row = StudentVerification.objects.filter(user=user).first()
    return {"eligibility": eligibility(user), "university_id": row.university_id if row else None,
            "affiliation_approved": bool(row and row.affiliation_active)}
