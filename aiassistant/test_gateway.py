import io
import json
import os
import wave
from unittest.mock import Mock, patch
import requests
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError
from common.exceptions import ConflictError
from common.models import FeatureFlag
from leaderboards.tests.board_helpers import make_world, student
from .gateway import invoke, AIUnavailable
from .models import AIRequest, AIUsage


def model(name, **extra):
    return {"id": name, "provider": "groq", "free_tier_confirmed": True, "verified_on": timezone.now().date().isoformat(),
            "rpm": 20, "rpd": 100, "tpm": 100000, "max_output": 100, "capabilities": ["chat", "transcribe"], **extra}


def reply(status=200, text="Synthetic grounded answer", code=""):
    response = Mock(status_code=status, content=b"synthetic", headers={})
    response.json.return_value = {"choices": [{"message": {"content": text}}], "text": text,
                                  "usage": {"prompt_tokens": 10, "completion_tokens": 5}, "error": {"code": code}}
    return response


class GatewayTests(TestCase):
    @patch("aiassistant.gateway.requests.post")
    def test_retired_model_falls_back_without_requiring_a_code_change(self, post):
        post.side_effect = [reply(404, code="model_not_found"), reply()]
        self.assertEqual(self.call()["model"], "secondary")
        self.assertEqual(post.call_count, 2)

    def setUp(self):
        world = make_world()
        self.user = student("gateway-user", world["physics"])
        self.foreign = student("gateway-foreign", world["civil"])
        FeatureFlag.objects.filter(name="courses_audio").update(enabled=True)
        self.env = patch.dict(os.environ, {"AI_MODEL_REGISTRY": json.dumps([model("primary"), model("secondary")]),
            "AI_GATEWAY_ENABLED": "true", "GROQ_API_KEY": "synthetic-placeholder", "AI_USER_DAILY_REQUESTS": "10",
            "AI_USER_REQUESTS_PER_MINUTE": "5", "AI_PROVIDER_RPM": "30", "AI_PROVIDER_RPD": "100",
            "AI_PROVIDER_AUDIO_SECONDS_HOUR": "120", "AI_PROVIDER_AUDIO_SECONDS_DAY": "240"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def call(self, **kwargs):
        return invoke(self.user, messages=[{"role": "user", "content": "Synthetic question"}], request_key=kwargs.pop("request_key", "test"), **kwargs)

    @patch("aiassistant.gateway.requests.post")
    def test_success_replay_and_owned_university_usage(self, post):
        post.return_value = reply()
        first = self.call()
        self.assertEqual(self.call(), first)
        self.assertEqual(post.call_count, 1)
        usage = AIUsage.objects.get()
        self.assertEqual(usage.request.user_id, self.user.pk)
        self.assertEqual(usage.input_tokens, 10)
        self.assertNotIn("user", post.call_args.kwargs["json"])
        self.assertFalse(hasattr(usage, "prompt"))
        with self.assertRaises(ConflictError):
            invoke(self.user, messages=[{"role": "user", "content": "Changed"}], request_key="test")

    @patch("aiassistant.gateway.requests.post")
    def test_model_limit_falls_back_and_provider_exhaustion_does_not(self, post):
        post.side_effect = [reply(429), reply()]
        self.assertEqual(self.call()["model"], "secondary")
        self.assertEqual(post.call_count, 2)
        post.reset_mock()
        post.side_effect = [reply(429, code="insufficient_quota")]
        with self.assertRaises(AIUnavailable):
            self.call(request_key="quota")
        self.assertEqual(post.call_count, 1)
        with self.assertRaises(AIUnavailable):
            self.call(request_key="cooldown")
        self.assertEqual(post.call_count, 1)

    @patch("aiassistant.gateway.requests.post", side_effect=requests.Timeout("PRIVATE_PROVIDER_ERROR"))
    def test_outage_is_bounded_sanitized_and_consumes_quota(self, post):
        with self.assertRaises(AIUnavailable) as caught:
            self.call()
        self.assertNotIn("PRIVATE", str(caught.exception))
        self.assertEqual(post.call_count, 2)
        self.assertEqual(AIRequest.objects.get().state, "failed")
        self.assertEqual(AIUsage.objects.count(), 2)
        self.assertFalse(AIUsage.objects.filter(error_code__contains="PRIVATE").exists())

    @patch("aiassistant.gateway.requests.post")
    def test_limits_configuration_flag_and_application_authorization(self, post):
        post.return_value = reply()
        os.environ["AI_USER_DAILY_REQUESTS"] = "1"
        self.call()
        with self.assertRaises(Throttled):
            self.call(request_key="second")
        with self.assertRaises(PermissionDenied):
            self.call(application="unauthorized", request_key="other")
        FeatureFlag.objects.filter(name="courses_audio").update(enabled=False)
        with self.assertRaises(PermissionDenied):
            self.call(request_key="flag")
        self.assertEqual(post.call_count, 1)

    @patch("aiassistant.gateway.requests.post")
    def test_whisper_wav_validation_and_audio_caps(self, post):
        post.return_value = reply(text="Synthetic transcription")
        stream = io.BytesIO()
        with wave.open(stream, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(8000)
            wav.writeframes(b"\0\0"*8000)
        self.assertEqual(invoke(self.user, audio=stream.getvalue(), purpose="transcribe", request_key="audio")["text"], "Synthetic transcription")
        self.assertEqual(AIUsage.objects.get().audio_seconds, 1)
        with self.assertRaises(ValidationError):
            invoke(self.user, audio=b"not audio", purpose="transcribe", request_key="bad")
        self.assertEqual(post.call_count, 1)

    def test_missing_or_paid_registry_fails_closed(self):
        os.environ["AI_MODEL_REGISTRY"] = json.dumps([model("paid", free_tier_confirmed=False)])
        with self.assertRaises(AIUnavailable):
            self.call()
