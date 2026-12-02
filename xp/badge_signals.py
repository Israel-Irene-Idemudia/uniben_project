from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import XPLedgerEntry


@receiver(post_save, sender=XPLedgerEntry, dispatch_uid="xp.badge_evaluation")
def ledger_badges(sender, instance, created, **kwargs):
    if created and instance.kind == "award" and not kwargs.get("raw"):
        from .badges import evaluate
        evaluate(instance.user, instance)
