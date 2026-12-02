"""Private contribution evidence; legacy verification is not rights clearance."""
from django.conf import settings
from django.db import models
from leaderboards.models import ArchiveRecord
from .contribution_storage import PrivateContributionStorage


class MaterialContribution(ArchiveRecord):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    course = models.ForeignKey("core.Course", on_delete=models.PROTECT)
    file = models.FileField(upload_to="private-contributions/%Y/%m/", storage=PrivateContributionStorage())
    sha256 = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=200)
    source = models.CharField(max_length=500)
    licence = models.CharField(max_length=500)
    publication_consent = models.BooleanField(default=False)
    scan_reference = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("review_contribution", "Review rights and academic material contributions")]


class ContributionDecision(ArchiveRecord):
    contribution = models.OneToOneField(MaterialContribution, on_delete=models.PROTECT, related_name="decision")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    outcome = models.CharField(max_length=20, choices=[("approved", "Approved"), ("rejected", "Rejected")])
    reason = models.CharField(max_length=500)
    rights_reference = models.CharField(max_length=500)
    reward_status = models.CharField(max_length=40)
    xp = models.OneToOneField("xp.XPLedgerEntry", null=True, on_delete=models.PROTECT)
    coins = models.OneToOneField("rewards.CoinTransaction", null=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
