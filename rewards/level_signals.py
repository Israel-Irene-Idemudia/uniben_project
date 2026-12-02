from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from xp.models import XPLedgerEntry


@receiver(pre_save, sender=XPLedgerEntry, dispatch_uid="coins.capture_level_crossing")
def capture(sender, instance, raw=False, **kwargs):
    if not raw:
        from .earning import level_candidates
        instance._coin_levels = level_candidates(instance)


@receiver(post_save, sender=XPLedgerEntry, dispatch_uid="coins.award_level_crossing")
def award(sender, instance, created, raw=False, **kwargs):
    if created and not raw and getattr(instance, "_coin_levels", None):
        from .earning import level_rewards
        level_rewards(instance, instance._coin_levels)
