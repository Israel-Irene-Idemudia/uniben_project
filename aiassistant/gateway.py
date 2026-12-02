"""Shared bounded Groq adapter. No prompts, keys or provider errors are persisted."""
import hashlib
import io
import json
import math
import os
import re
import time
import wave
from datetime import date
from decimal import Decimal, InvalidOperation
from datetime import timedelta
import requests
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError, Throttled
from cbt.past_questions_services import require_active
from common.exceptions import ConflictError
from common.flags import is_enabled
from news.services import university_id_for
from .models import AIRequest, AIUsage, AICircuit


class AIUnavailable(APIException):
    status_code = 503
    default_detail = "AI is temporarily unavailable. Please try again later."
    default_code = "ai_unavailable"


def integer(name, maximum):
    try:
        value = int(os.environ.get(name, ""))
        if not 1 <= value <= maximum:
            raise ValueError
        return value
    except ValueError:
        raise AIUnavailable("AI limits require operator configuration.") from None


def registry(capability):
    try:
        rows = json.loads(os.environ.get("AI_MODEL_REGISTRY", "[]"))
        if not isinstance(rows, list) or len(rows) > 8:
            raise ValueError
        valid = []
        seen = set()
        for row in rows:
            if (not isinstance(row, dict) or row.get("provider") != "groq"
                    or row.get("free_tier_confirmed") is not True or not row.get("verified_on")
                    or not re.fullmatch(r"[A-Za-z0-9_./-]{1,120}", row.get("id", ""))):
                raise ValueError
            if row["id"] in seen or not isinstance(row.get("capabilities"), list) or not row["capabilities"] or set(row["capabilities"])-{"chat", "transcribe"}:
                raise ValueError
            seen.add(row["id"])
            verified = date.fromisoformat(row["verified_on"])
            if verified > timezone.now().date() or (timezone.now().date()-verified).days > 90:
                raise ValueError
            for key in ("rpm", "rpd", "tpm", "max_output"):
                if type(row.get(key)) is not int or row[key] <= 0:
                    raise ValueError
            if capability in row.get("capabilities", []):
                valid.append(row)
        if not valid:
            raise ValueError
        return valid[:3]
    except (ValueError, TypeError, KeyError):
        raise AIUnavailable("No verified free-tier model is configured.") from None


def authorize(user, application):
    require_active(user)
    university = university_id_for(user)
    if university is None or not is_enabled("courses_audio", user):
        raise PermissionDenied("AI is unavailable for this account.")
    if application != "skholar" and (not user.has_perm("aiassistant.use_gateway_for_apps")
            or application not in os.environ.get("AI_AUTHORIZED_APPLICATIONS", "").split(",")):
        raise PermissionDenied("Application is not authorized.")
    if os.environ.get("AI_GATEWAY_ENABLED") != "true" or not os.environ.get("GROQ_API_KEY"):
        raise AIUnavailable()
    return university


@transaction.atomic
def reserve_request(user, key, fingerprint, purpose, application):
    university = authorize(user, application)
    get_user_model().objects.select_for_update().get(pk=user.pk)
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key):
        raise ValidationError("A bounded request key is required.")
    prior = AIRequest.objects.filter(user=user, key=key).first()
    if prior:
        if prior.fingerprint != fingerprint or prior.university_id != university:
            raise ConflictError("AI request key already identifies a different request.")
        if prior.state == "complete" and prior.response is not None:
            return prior
        raise ConflictError("AI request is already pending or failed; use a new key to retry a failed request.")
    now = timezone.now()
    daily = integer("AI_USER_DAILY_REQUESTS", 10000)
    minute = integer("AI_USER_REQUESTS_PER_MINUTE", 1000)
    rows = AIRequest.objects.filter(user=user)
    if rows.filter(created_at__gte=now-timedelta(days=1)).count() >= daily or rows.filter(created_at__gte=now-timedelta(minutes=1)).count() >= minute:
        raise Throttled(wait=60)
    return AIRequest.objects.create(user=user, university_id=university, key=key, fingerprint=fingerprint,
                                    purpose=purpose, application=application)


@transaction.atomic
def reserve_attempt(request, model, capability, budget, audio_seconds=0):
    circuit, _ = AICircuit.objects.get_or_create(key="groq")
    circuit = AICircuit.objects.select_for_update().get(pk=circuit.pk)
    now = timezone.now()
    if circuit.retry_at and circuit.retry_at > now:
        raise AIUnavailable()
    per_model = AICircuit.objects.filter(key="groq:"+model["id"]).first()
    if per_model and per_model.retry_at and per_model.retry_at > now:
        return None
    all_usage = AIUsage.objects.all()
    minute = all_usage.filter(created_at__gte=now-timedelta(minutes=1))
    day = all_usage.filter(created_at__gte=now-timedelta(days=1))
    if minute.count() >= integer("AI_PROVIDER_RPM", 10000) or day.count() >= integer("AI_PROVIDER_RPD", 1000000):
        raise AIUnavailable("Provider allowance is temporarily exhausted.")
    selected = minute.filter(model=model["id"])
    used = selected.aggregate(total=Sum("reserved_tokens"))["total"] or 0
    if selected.count() >= model["rpm"] or day.filter(model=model["id"]).count() >= model["rpd"] or used+budget > model["tpm"]:
        return None
    if capability == "transcribe":
        hour_used = all_usage.filter(created_at__gte=now-timedelta(hours=1)).aggregate(total=Sum("audio_seconds"))["total"] or 0
        day_used = day.aggregate(total=Sum("audio_seconds"))["total"] or 0
        if hour_used+audio_seconds > integer("AI_PROVIDER_AUDIO_SECONDS_HOUR", 1000000) or day_used+audio_seconds > integer("AI_PROVIDER_AUDIO_SECONDS_DAY", 10000000):
            raise AIUnavailable("Provider audio allowance is temporarily exhausted.")
    return AIUsage.objects.create(request=request, model=model["id"], capability=capability,
                                  reserved_tokens=budget, audio_seconds=audio_seconds)


def cooldown(key, seconds):
    seconds = max(1, min(seconds, 86400))
    with transaction.atomic():
        row, _ = AICircuit.objects.get_or_create(key=key)
        row = AICircuit.objects.select_for_update().get(pk=row.pk)
        until = timezone.now()+timedelta(seconds=seconds)
        if row.retry_at is None or row.retry_at < until:
            row.retry_at = until
            row.save(update_fields=["retry_at"])


def measured_cost(model, counts, audio_seconds):
    try:
        if audio_seconds:
            rate = Decimal(str(model["audio_cost_per_second"]))
            total = rate*audio_seconds
        else:
            first = Decimal(str(model["input_cost_per_million"]))
            second = Decimal(str(model["output_cost_per_million"]))
            if first < 0 or second < 0:
                return None
            total = (first*counts["input_tokens"]+second*counts["output_tokens"])/1000000
        return total.quantize(Decimal("0.00000001")) if total.is_finite() and total >= 0 else None
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return None  # Missing measured prices remain unknown, never silently zero.


def invoke(user, *, messages=None, audio=None, request_key, purpose="chat", application="skholar"):
    if purpose not in {"chat", "rag", "transcribe"}:
        raise ValidationError("Unsupported AI purpose.")
    capability = "transcribe" if purpose == "transcribe" else "chat"
    models = registry(capability)
    if audio is not None:
        if capability != "transcribe" or len(audio) > 25*1024*1024:
            raise ValidationError("Use bounded PCM WAV audio.")
        try:
            with wave.open(io.BytesIO(audio), "rb") as wav:
                seconds = math.ceil(wav.getnframes()/wav.getframerate())
                expected = wav.getnframes()*wav.getnchannels()*wav.getsampwidth()
                if wav.getcomptype() != "NONE" or not 1 <= seconds <= 120 or len(wav.readframes(wav.getnframes())) != expected:
                    raise ValueError
        except (wave.Error, EOFError, ValueError, ZeroDivisionError):
            raise ValidationError("Use a valid PCM WAV recording up to 120 seconds.") from None
        fingerprint_input = audio
    else:
        seconds = 0
        if capability != "chat" or not isinstance(messages, list) or not messages:
            raise ValidationError("Messages are required.")
        fingerprint_input = json.dumps(messages, sort_keys=True).encode()
        if len(fingerprint_input) > 32000:
            raise ValidationError("AI input is too large.")
    fingerprint = hashlib.sha256(json.dumps([purpose, application]).encode()+fingerprint_input).hexdigest()
    logical = reserve_request(user, request_key, fingerprint, purpose, application)
    if logical.state == "complete":
        return logical.response
    try:
        for model in models:
            maximum = min(model["max_output"], 2048)
            budget = len(fingerprint_input)+maximum if capability == "chat" else 0
            attempt = reserve_attempt(logical, model, capability, budget, seconds)
            if attempt is None:
                continue
            started = time.monotonic()
            try:
                headers = {"Authorization": "Bearer "+os.environ["GROQ_API_KEY"]}
                if capability == "chat":
                    response = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers,
                        json={"model": model["id"], "messages": messages, "max_completion_tokens": maximum}, timeout=(5, 30), allow_redirects=False)
                else:
                    response = requests.post("https://api.groq.com/openai/v1/audio/transcriptions", headers=headers,
                        data={"model": model["id"], "response_format": "json"}, files={"file": ("recording.wav", audio, "audio/wav")},
                        timeout=(5, 30), allow_redirects=False)
                if len(response.content) > 2*1024*1024:
                    raise ValueError
                if response.status_code != 200:
                    error = "provider_rejected"
                    try:
                        code = response.json().get("error", {}).get("code", "")
                    except (ValueError, AttributeError):
                        code = ""
                    provider_wide = response.status_code in {401, 403} or code in {"insufficient_quota", "organization_quota_exceeded"}
                    unavailable_model = response.status_code == 404 or code in {"model_not_found", "model_decommissioned"}
                    if unavailable_model:
                        cooldown("groq:"+model["id"], 300)
                    if response.status_code == 429 or provider_wide:
                        try:
                            delay = int(response.headers.get("retry-after", 60))
                        except (ValueError, TypeError):
                            delay = 60
                        cooldown("groq" if provider_wide else "groq:"+model["id"], delay)
                        error = "provider_quota" if provider_wide else "model_rate_limit"
                    AIUsage.objects.filter(pk=attempt.pk).update(state="failed", error_code=error,
                        latency_ms=int((time.monotonic()-started)*1000))
                    if provider_wide or not unavailable_model and response.status_code not in {408, 429, 500, 502, 503, 504}:
                        raise AIUnavailable()
                    continue
                data = response.json()
                text = data["text"] if capability == "transcribe" else data["choices"][0]["message"]["content"]
                if not isinstance(text, str) or not text.strip() or len(text) > 32000:
                    raise ValueError
                usage = data.get("usage", {})
                counts = {key: usage.get(source) if type(usage.get(source)) is int and usage[source] >= 0 else None
                          for key, source in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens"))}
                AIUsage.objects.filter(pk=attempt.pk).update(state="complete", **counts, cost=measured_cost(model, counts, seconds),
                    latency_ms=int((time.monotonic()-started)*1000))
                result = {"text": text, "model": model["id"], "usage_id": attempt.pk}
                AIRequest.objects.filter(pk=logical.pk).update(state="complete", response=result)
                return result
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError):
                AIUsage.objects.filter(pk=attempt.pk).update(state="failed", error_code="provider_unavailable",
                    latency_ms=int((time.monotonic()-started)*1000))
        raise AIUnavailable()
    except Exception:
        AIRequest.objects.filter(pk=logical.pk).update(state="failed")
        raise
