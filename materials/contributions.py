"""Contribution approvals are private, attributable and reward-atomic.

No public file URL or automatic RAG publication. An explicitly configured private
storage and trusted scanner are required; absence fails closed.
"""
import hashlib
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import storages
from django.db import transaction
from django.utils.module_loading import import_string
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from accounts.student_verification import eligibility
from common.exceptions import ConflictError
from common.services import log_audit
from news.services import university_id_for
from rewards import economy
from .models import MaterialContribution, ContributionDecision


def enabled(user):
    economy.require(user)
    economy.require(user, "material_contributions_v1")


def scan(upload):
    backend = getattr(settings, "CONTRIBUTION_SCANNER", "")
    if not backend:
        raise ValidationError("Contribution security scanning is unavailable.")
    result = import_string(backend)(upload)
    upload.seek(0)
    if not isinstance(result, dict) or result.get("clean") is not True or not isinstance(result.get("reference"), str) or not 1 <= len(result["reference"]) <= 200:
        raise ValidationError("Contribution did not pass security scanning.")
    return result["reference"]


@transaction.atomic
def submit(*, user, course_id, title, source, licence, publication_consent, upload):
    enabled(user)
    if eligibility(user) != "eligible":
        raise PermissionDenied("Verified student contribution eligibility required.")
    if publication_consent is not True or any(not isinstance(v, str) or not v.strip() or len(v) > limit for v, limit in ((title, 200), (source, 500), (licence, 500))):
        raise ValidationError("Title, source, rights declaration and explicit publication consent are required.")
    from core.models import Course, University
    university_id = university_id_for(user)
    course = Course.objects.filter(pk=course_id, level__department__faculty__university_id=university_id).first()
    if course is None:
        raise NotFound("University course not found.")
    # Serialize duplicate claims without exposing another submitter's identity.
    list(University.objects.select_for_update().order_by("pk"))
    if not upload or not 1 <= upload.size <= 10 * 1024 * 1024:
        raise ValidationError("Upload a PDF up to 10 MiB.")
    data = upload.read()
    upload.seek(0)
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise ValidationError("A structurally recognizable PDF is required.")
    digest = hashlib.sha256(data).hexdigest()
    if MaterialContribution.objects.filter(sha256=digest).exists():
        raise ConflictError("This content cannot receive another contribution claim.")
    scan_reference = scan(upload)
    alias = getattr(settings, "CONTRIBUTION_PRIVATE_STORAGE_ALIAS", "")
    if not alias or alias == "default":
        raise ValidationError("Private contribution storage is unavailable.")
    storage = storages[alias]
    # Store only an opaque private key. Never expose storage URLs through APIs.
    import uuid
    stored = storage.save(f"private-contributions/{uuid.uuid4().hex}.pdf", upload)
    try:
        row = MaterialContribution.objects.create(user=user, university_id=university_id, course=course,
            file=stored, sha256=digest, title=title.strip(), source=source.strip(), licence=licence.strip(),
            publication_consent=True, scan_reference=scan_reference)
        log_audit(actor=user, action="contribution.submit", target_type="MaterialContribution", target_id=row.pk,
            reason="Student submitted private material for rights and usefulness review", after={"course_id": course.pk})
        return row
    except Exception:
        storage.delete(stored)
        raise


@transaction.atomic
def review(*, actor, contribution_id, outcome, why, rights_reference=""):
    enabled(actor)
    if not actor.is_staff or not actor.has_perm("materials.review_contribution"):
        raise PermissionDenied("Contribution review permission required.")
    why = economy.reason(why)
    row = MaterialContribution.objects.filter(pk=contribution_id, university_id=university_id_for(actor)).first()
    if row is None:
        raise NotFound("University contribution not found.")
    if row.user_id == actor.pk:
        raise PermissionDenied("Contributors cannot approve their own material.")
    user = get_user_model().objects.select_for_update().get(pk=row.user_id)
    old = ContributionDecision.objects.filter(contribution=row).first()
    if old:
        if (old.outcome, old.reason, old.rights_reference) != (outcome, why, rights_reference):
            raise ConflictError("The contribution already has an immutable decision.")
        return old
    if outcome not in ("approved", "rejected"):
        raise ValidationError("Approve or reject the contribution.")
    if outcome == "approved" and (not isinstance(rights_reference, str) or not rights_reference.strip() or len(rights_reference) > 500):
        raise ValidationError("Approval requires verified rights and nonduplicate usefulness evidence.")
    status, xp, coins = "rejected", None, None
    if outcome == "approved":
        # The legacy store has no content hashes or rights history. Until its
        # restored-copy fingerprint reconciliation is implemented, fail closed
        # rather than granting a second reward for previously verified content.
        from .models import Material
        from xp.models import XPLedgerEntry
        if Material.objects.exists() or XPLedgerEntry.objects.filter(reason_code="material_verified").exists():
            raise ConflictError("Legacy material fingerprint reconciliation is required before new contribution rewards.")
        enabled(user)
        if eligibility(user) != "eligible" or university_id_for(user) != row.university_id:
            raise PermissionDenied("Contributor is no longer eligible in this university.")
        rule = economy.rule_for("contribution")
        if rule is None:
            raise ConflictError("Publish a reviewed contribution Coin rule before approval.")
        _, _, week, end, _ = economy.windows(user, timezone.now())
        count = ContributionDecision.objects.filter(contribution__user=user, reward_status="awarded", created_at__gte=week, created_at__lt=end).count()
        if count >= 2:
            status = "weekly_cap"
        else:
            coins = economy._award_locked(user=user, code="contribution", source_type="contribution", source_id=row.pk)
            if coins is None or coins.amount <= 0:
                raise ConflictError("Contribution policy cannot issue the paired reward; review configuration.")
            from xp.services import award_approved_contribution
            xp = award_approved_contribution(user=user, contribution=row, actor=actor)
            status = "awarded"
    result = ContributionDecision.objects.create(contribution=row, actor=actor, outcome=outcome, reason=why,
        rights_reference=rights_reference, reward_status=status, xp=xp, coins=coins)
    log_audit(actor=actor, action="contribution."+outcome, target_type="ContributionDecision", target_id=result.pk,
        reason=why, after={"contribution_id": row.pk, "reward_status": status})
    return result
