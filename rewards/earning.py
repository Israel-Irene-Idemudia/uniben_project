"""Verified domain adapters; no generic client reward-claim endpoint."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from accounts.student_verification import eligibility
from common.exceptions import ConflictError
from common.flags import is_enabled
from news.services import university_id_for
from . import economy
from .models import CoinTransaction, CoinRule, LevelCoinAward, TournamentCoinSettlement


def enabled(user):
    return is_enabled("coins_v1", user) and is_enabled("coin_earnings_v1", user) and eligibility(user) == "eligible"


@transaction.atomic
def quest_reward(progress):
    user = get_user_model().objects.select_for_update().get(pk=progress.user_id)
    if not enabled(user):
        return None
    from quests.models import QuestProgress
    row = QuestProgress.objects.select_for_update(of=("self",)).select_related("quest", "ledger_entry").get(pk=progress.pk)
    if (row.state != "claimed" or row.quest.kind == "group" or row.quest.repeatable or
            row.quest.university_id != university_id_for(user) or row.claimed_at is None or
            row.ledger_entry_id is None or row.ledger_entry.user_id != user.pk or
            row.ledger_entry.reason_code != "quest_complete" or row.ledger_entry.source_record_id != str(row.quest_id)):
        return None
    # The authoritative quest completion service already validated the proof;
    # no mutation or retry path may reinterpret it as a fresh claim.
    return economy._award_locked(user=user, code="quest", source_type="quest", source_id=row.quest_id,
        eligible_at=row.claimed_at, metadata={"progress_id": row.pk, "xp_entry_id": row.ledger_entry_id})


def level_candidates(entry):
    if entry.pk is not None or entry.kind != "award" or entry.amount <= 0 or not transaction.get_connection().in_atomic_block:
        return []
    if not is_enabled("coins_v1", entry.user) or not is_enabled("coin_earnings_v1", entry.user):
        return []
    user = get_user_model().objects.select_for_update().get(pk=entry.user_id)
    if not enabled(user):
        return []
    from xp.services import get_lifetime_xp, _effective_levels
    before = max(0, get_lifetime_xp(user))
    return [cfg for cfg in _effective_levels() if cfg.level > 0 and before < cfg.xp_threshold <= before+entry.amount]


@transaction.atomic
def level_rewards(entry, candidates):
    user = get_user_model().objects.select_for_update().get(pk=entry.user_id)
    if not enabled(user):
        return
    for definition in candidates:
        if LevelCoinAward.objects.filter(user=user, level=definition.level).exists():
            continue
        coins = economy._award_locked(user=user, code="level", source_type="level", source_id=definition.level,
            eligible_at=entry.created_at, metadata={"xp_entry_id": entry.pk, "definition_id": definition.pk,
                                                   "threshold": definition.xp_threshold})
        if coins is not None:
            LevelCoinAward.objects.create(user=user, level=definition.level, definition=definition, trigger=entry, coins=coins)


@transaction.atomic
def tournament_reward(*, entry, result, actor, why):
    from cbt.models import Tournament, TournamentAppeal
    from cbt.tournaments import staff, integrity_status
    tournament = Tournament.objects.select_for_update().get(pk=entry.tournament_id)
    staff(actor, tournament.university_id, "settle_tournament_rewards")
    why = economy.reason(why)
    if (tournament.state != "finalized" or result.phase != "finalized" or result.tournament_id != tournament.pk or
            tournament.results.order_by("-version").first().pk != result.pk or
            TournamentAppeal.objects.filter(entry__tournament=tournament, state="pending").exists()):
        raise ConflictError("Only the latest finalized result after resolved appeals may settle Coins.")
    user = get_user_model().objects.select_for_update().get(pk=entry.user_id)
    if not is_enabled("coins_v1", user) or not is_enabled("coin_earnings_v1", user):
        return None
    standing = next((row for row in result.entries if row["entry_id"] == entry.pk), None)
    initial = tournament.results.filter(phase="finalized").order_by("version").first()
    rank = standing["rank"] if standing else None
    code = {1: "tournament_first", 2: "tournament_second", 3: "tournament_third"}.get(rank)
    rule = CoinRule.objects.filter(code=code, effective_at__lte=initial.created_at).order_by("-effective_at", "-version").first() if code else None
    if code and (rule is None or not rule.enabled):
        return None  # No inferred retroactive entitlement.
    desired = rule.amount if rule else 0
    movements = TournamentCoinSettlement.objects.filter(entry=entry, movement__isnull=False)
    previous = movements.aggregate(total=Sum("movement__amount"))["total"] or 0
    status = "applied"
    if desired > previous and (eligibility(user) != "eligible" or university_id_for(user) != tournament.university_id):
        status = "pending_eligibility"
    if desired and integrity_status(entry) != "cleared":
        status = "pending_integrity"
    delta = desired-previous
    if delta > 0 and economy.rule_for(code) is None:
        status = "pending_rule"
    if delta < 0 and economy.balance(user)+delta < 0:
        status = "pending_balance"
    prior = TournamentCoinSettlement.objects.filter(entry=entry, result=result).order_by("-pk").first()
    if prior and (prior.status, prior.desired, prior.previous) == (status, desired, previous):
        return prior
    if prior and prior.status == "applied" and desired == previous:
        return prior
    movement = None
    if status == "applied" and delta:
        original = movements.select_related("movement").order_by("pk").first()
        movement = CoinTransaction.objects.create(user=user, university_id=tournament.university_id,
            amount=delta, kind="award" if delta > 0 else "adjustment", rule=rule,
            source_type="tournament_placement", source_id=f"{entry.pk}:v{result.version}",
            idempotency_key=f"tournament-coins:{entry.pk}:v{result.version}",
            original=original.movement if original else None, actor=actor, reason=why,
            metadata={"entry_id": entry.pk, "result_id": result.pk, "rank": rank, "desired": desired,
                      "timezone": tournament.university.competition_timezone})
    settlement = TournamentCoinSettlement.objects.create(entry=entry, result=result, desired=desired,
        previous=previous, status=status, movement=movement, actor=actor, reason=why)
    economy.audit(actor, "tournament."+status, settlement, why)
    return settlement
