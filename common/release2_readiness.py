"""Value-free, read-only readiness facts. Local checks never sign off a release."""
import importlib.util
import os
from django.db import connection
from django.conf import settings
from common.models import FeatureFlag
from aiassistant.gateway import registry, AIUnavailable

EXTERNAL_GATES = (
    "deployment_branch_database_and_webhook_isolation", "postgresql_concurrency_and_query_plans",
    "restored_copy_migration_and_preservation_signatures", "database_upload_restore_and_write_preserving_rollback",
    "approved_cohort_device_and_live_load_results", "both_clients_and_legacy_contract_review",
    "local_embedding_model_resources_pgvector_and_semantic_quality", "groq_account_free_tier_entitlement_and_live_limits",
    "staging_outage_quota_and_citation_quality_demonstration", "approved_speech_adapter_voice_and_rights",
    "effective_security_advisories_and_human_privacy_review", "measured_total_operating_cost_and_budget",
    "reward_policy_reconciliation_backfill_and_future_rule_activation", "group_quest_policy_and_presence_integration",
    "beta_accessibility_review_and_israel_javin_signatures",
)


def report():
    try:
        chat = len(registry("chat")) >= 2
    except AIUnavailable:
        chat = False
    try:
        transcription = bool(registry("transcribe"))
    except AIUnavailable:
        transcription = False
    flags = {row.name: row.enabled for row in FeatureFlag.objects.filter(name__in=["badges", "friends", "classrooms", "courses_audio", "practice_rewards_v1", "student_verification", "student_return_rewards_v1", "collective_v1", "tournaments_v1", "official_tournament_rewards_v1", "theory_marking_v1", "coins_v1", "coin_earnings_v1", "coin_shop_v1", "material_contributions_v1", "legacy_rewards_frozen_v1"])}
    return {"production_approved": False, "ready_for_public_release": False,
        "local_facts": {"database_vendor": connection.vendor, "postgresql_backend": connection.vendor == "postgresql",
            "two_verified_free_tier_chat_models_configured": chat, "transcription_model_configured": transcription,
            "provider_key_present": bool(os.environ.get("GROQ_API_KEY")),
            "student_verification_hash_key_configured": len(getattr(settings, "STUDENT_VERIFICATION_HASH_KEY", "")) >= 32,
            "embedding_backend_configured": bool(os.environ.get("AI_EMBEDDING_BACKEND")),
            "sentence_transformers_installed": importlib.util.find_spec("sentence_transformers") is not None,
            "torch_installed": importlib.util.find_spec("torch") is not None,
            "pgvector_python_package_installed": importlib.util.find_spec("pgvector") is not None,
            "approved_speech_adapter_configured": bool(os.environ.get("AI_SPEECH_BACKEND")) and os.environ.get("AI_SPEECH_APPROVED") == "true",
            "feature_flags": flags},
        "external_evidence_required": list(EXTERNAL_GATES),
        "note": "Configuration attestations and package presence do not verify live entitlement, model quality, resources or release acceptance."}
