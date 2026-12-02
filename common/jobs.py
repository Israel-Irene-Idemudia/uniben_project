"""Leased database jobs, with explicitly authored retry policy and no broker."""
from dataclasses import asdict
from datetime import timedelta
import json
import uuid
from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from common.exceptions import ConflictError
from common.models import BackgroundJob
from common.services import get_setting, log_audit

KINDS = {"feed", "leaderboard", "notifications", "push", "analytics", "course_pipeline", "course_costs"}


def enqueue(kind, key, payload):
    if kind not in KINDS or not isinstance(payload, dict) or not key or len(key) > 200:
        raise ValueError("Unsupported job or key/payload.")
    policy = get_setting("jobs.policy")
    if not isinstance(policy, dict) or set(policy) != {"max_attempts", "lease_seconds", "retry_seconds"} or any(type(policy[k]) is not int for k in policy) or policy["max_attempts"] < 1 or policy["lease_seconds"] < 1 or policy["retry_seconds"] < 0:
        return None
    row, _ = BackgroundJob.objects.get_or_create(key=key, defaults={"kind": kind, "payload": payload, "policy": policy, "available_at": timezone.now()})
    if row.kind != kind or row.payload != payload:
        raise ConflictError("Job key already identifies a different operation.")
    return row


def claim():
    now = timezone.now()
    with transaction.atomic():
        row = BackgroundJob.objects.select_for_update(skip_locked=connection.features.has_select_for_update_skip_locked).filter(Q(state="pending", available_at__lte=now) | Q(state="running", lease_until__lte=now)).order_by("available_at", "pk").first()
        if row is None:
            return None
        if row.attempts >= row.policy["max_attempts"]:
            row.state, row.error_code = "failed", "lease_exhausted"
        else:
            row.state, row.attempts = "running", row.attempts+1
            row.lease_until = now+timedelta(seconds=row.policy["lease_seconds"])
            row.claim_token = uuid.uuid4()
        row.save()
        return row


def dispatch(job):
    if job.kind == "course_costs":
        from course.costs import scan_alerts
        return scan_alerts()
    if job.kind == "course_pipeline":
        from course.learning import section_for, require_reviewer
        actor = get_user_model().objects.get(pk=job.payload["actor_id"])
        section = section_for(actor, job.payload["section_id"])
        require_reviewer(actor, section.course)
        task = job.payload["task"]
        if task == "index":
            from course.rag import index_source
            count = index_source(section.source_id, actor)
            for following in ("explanation", "original_audio"):
                enqueue("course_pipeline", f"course-after-index:{section.pk}:{following}", {"section_id": section.pk,
                    "actor_id": actor.pk, "task": following, "request_key": f"course-generate:{section.pk}"})
            return {"chunks": count}
        if task == "explanation":
            from course.rag import generate_explanation
            return {"explanation_id": generate_explanation(section.pk, actor, job.payload["request_key"]).pk}
        if task in {"original_audio", "explained_audio"}:
            from course.audio import generate_audio
            return {"audio_id": generate_audio(section.pk, actor, "original" if task == "original_audio" else "explained").pk}
        raise ValueError("Unsupported course pipeline task.")
    if job.kind == "analytics":
        from app_analytics.emission import sync_audit_events
        return sync_audit_events(job.payload.get("after_id", 0), job.payload.get("limit", 1000))
    if job.kind in {"notifications", "push"}:
        from notifications.delivery import scan_triggers, deliver
        return scan_triggers() if job.kind == "notifications" else deliver(job.payload["notification_id"])
    if job.kind == "feed":
        from news.feed import assemble_feed
        snapshot = assemble_feed(get_user_model().objects.get(pk=job.payload["user_id"]))
        return {"snapshot_id": snapshot.pk}
    if job.kind == "leaderboard":
        from leaderboards.boards import personal_board, resolve_window
        window = resolve_window(job.payload["period"])
        if window is None:
            raise ValueError("No open leaderboard period")
        return asdict(personal_board(scope=job.payload["scope"], unit_id=job.payload["unit_id"], window=window, viewer_id=None, limit=job.payload["limit"]))
    raise ValueError("Unsupported job handler.")


def run_one():
    job = claim()
    if job is None:
        return False
    if job.state == "failed":
        return True
    try:
        result = json.loads(json.dumps(dispatch(job), cls=DjangoJSONEncoder))
        fields = {"state": "succeeded", "result": result, "error_code": "", "lease_until": None}
    except Exception as exc:
        fields = {"state": "failed" if job.attempts >= job.policy["max_attempts"] else "pending", "error_code": type(exc).__name__, "available_at": timezone.now()+timedelta(seconds=job.policy["retry_seconds"]), "lease_until": None}
    with transaction.atomic():
        changed = BackgroundJob.objects.filter(pk=job.pk, state="running", claim_token=job.claim_token).update(**fields)
        if changed:
            log_audit(actor=None, action="job."+fields["state"], target_type="BackgroundJob", target_id=job.pk, reason="Background worker recorded outcome", after={"kind": job.kind, "attempt": job.attempts, "error_code": fields.get("error_code", "")})
    return True
