"""Read-only legacy balance evidence. No conversion or entitlement inference."""
from django.db.models import Count, Sum
from accounts.models import UserProfile
from xp.models import XPLedgerEntry
from .models import Redemption, RewardCatalog


def legacy_report(*, using="default"):
    ledger = XPLedgerEntry.objects.using(using)
    receipts = Redemption.objects.using(using)
    balances = dict(ledger.values("user_id").annotate(total=Sum("amount")).values_list("user_id", "total"))
    profiles = dict(UserProfile.objects.using(using).values_list("user_id", "points"))
    discrepancies = [{"user_id": user_id, "profile_points": profiles.get(user_id),
                      "ledger_balance": balances.get(user_id, 0)}
                     for user_id in sorted(set(balances) | set(profiles))
                     if profiles.get(user_id) != balances.get(user_id, 0)]
    broken = []
    for row in receipts.select_related("ledger_entry").iterator():
        entry = row.ledger_entry
        if entry is not None and (entry.user_id != row.user_id or entry.kind != "spend" or entry.amount != -row.point_cost):
            broken.append(row.pk)
    from materials.models import Material
    return {"schema_version": 1, "mode": "read_only_no_conversion", "conversion_rate": None,
            "profile_count": len(profiles), "profile_points_total": sum(profiles.values()),
            "ledger_by_kind": list(ledger.values("kind").annotate(count=Count("id"), total=Sum("amount")).order_by("kind")),
            "ledger_by_source": list(ledger.values("source_feature").annotate(total=Sum("amount")).order_by("source_feature")),
            "redemptions": receipts.count(), "unlinked_redemptions": receipts.filter(ledger_entry__isnull=True).count(),
            "invalid_linked_redemption_ids": broken,
            "catalogue": list(RewardCatalog.objects.using(using).values("reward_type", "point_cost", "is_active").order_by("reward_type")),
            "material_rows": Material.objects.using(using).count(),
            "legacy_material_awards": ledger.filter(reason_code="material_verified").count(),
            "discrepancies": discrepancies,
            "review_required": True}
