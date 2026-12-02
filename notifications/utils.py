import json
import requests
from django.conf import settings

ONESIGNAL_URL = "https://api.onesignal.com/notifications"

def send_onesignal_notification(title, message, external_ids=None, *, timeout=None, idempotency_key=None):
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Authorization": f"Basic {settings.ONESIGNAL_REST_API_KEY}",  # ✅ FIXED
    }
    payload = {
        "app_id": settings.ONESIGNAL_APP_ID,
        "headings": {"en": title},
        "contents": {"en": message},
    }

    if external_ids:
        payload["include_aliases"] = {"external_id": [str(x) for x in external_ids]}
    else:
        payload["included_segments"] = ["All"]  # ✅ better default

    if idempotency_key:
        payload.update(idempotency_key=str(idempotency_key), target_channel="push")
    kwargs = {"timeout": timeout} if timeout is not None else {}
    resp = requests.post(ONESIGNAL_URL, headers=headers, data=json.dumps(payload), **kwargs)
    try:
        return resp.json()
    except Exception:
        return {"error": resp.text}
