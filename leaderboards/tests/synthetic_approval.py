"""Isolated legacy lifecycle fixtures. These are NOT approved business policies.

Older tests exercise lifecycle/math with deliberately small/incomplete rule
examples. Direct fixture evidence keeps those tests isolated; real approval
validation is tested through approve_rule_set in test_collective.py.
"""
from leaderboards.collective import configuration_hash
from leaderboards.models import ContributionRuleApproval
from leaderboards.services import activate_rule_set as actual_activate


def activate_synthetic(rule_set, *, actor, reason):
    if not rule_set.approvals.filter(configuration_hash=configuration_hash(rule_set)).exists():
        ContributionRuleApproval.objects.create(rule_set=rule_set, configuration_hash=configuration_hash(rule_set), approved_by=actor, reason="SYNTHETIC legacy test evidence only; never business policy.") if actor is not None else None
    return actual_activate(rule_set, actor=actor, reason=reason)
