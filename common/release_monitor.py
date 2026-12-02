"""Standalone, sanitised health/readiness checks; no Django setup or secrets."""
import json
import math
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def https_base(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("An explicit HTTPS base without credentials/query/fragment is required.")
    return value.rstrip("/")


def fetch(url: str, timeout: float) -> dict:
    # Do not follow redirects into another host or forward credentials.
    opener = build_opener(NoRedirects())
    with opener.open(Request(url, headers={"Accept": "application/json"}), timeout=timeout) as response:
        body = response.read(16385)
        if response.status != 200 or len(body) > 16384:
            raise ValueError("Invalid probe response.")
        return json.loads(body)


def probe(base: str, timeout: float, reader=fetch, alert=None) -> dict:
    base = https_base(base)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("An explicit positive timeout is required.")
    results = {}
    for name, expected in (("health", "ok"), ("ready", "ready")):
        try:
            body = reader(base + "/api/v1/" + name, timeout)
            results[name] = "ok" if isinstance(body, dict) and body.get("status") == expected else "failed"
        except Exception:
            # Provider/DB errors may carry URLs or credentials; never forward them.
            results[name] = "failed"
    report = {"service": "skholar", "checks": results, "ok": all(v == "ok" for v in results.values())}
    if not report["ok"] and alert is not None:
        alert(report)
    return report


def webhook(url: str, payload: dict, timeout: float) -> None:
    target = https_base(url)
    request = Request(target, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with build_opener(NoRedirects()).open(request, timeout=timeout) as response:
        if not 200 <= response.status < 300:
            raise ValueError("Alert delivery failed.")
