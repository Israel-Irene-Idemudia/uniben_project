"""Value-free configuration findings; no automatic production hardening."""
import re


def configuration_checks(settings) -> dict:
    secret = settings.SECRET_KEY
    root_level = str(settings.LOGGING.get("root", {}).get("level", "WARNING")).upper()
    return {
        "debug_disabled": not settings.DEBUG,
        "nondevelopment_secret": len(secret) >= 50 and not secret.startswith("django-insecure-"),
        "explicit_allowed_hosts": bool(settings.ALLOWED_HOSTS) and "*" not in settings.ALLOWED_HOSTS,
        "https_redirect": settings.SECURE_SSL_REDIRECT,
        "secure_session_cookie": settings.SESSION_COOKIE_SECURE,
        "secure_csrf_cookie": settings.CSRF_COOKIE_SECURE,
        "hsts_configured": settings.SECURE_HSTS_SECONDS > 0,
        "cors_not_allow_all": not getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False),
        "root_logging_not_debug": root_level not in {"DEBUG", "NOTSET", "0", "10"},
        "no_test_password_hashers": not any("MD5" in h or "Unsalted" in h for h in settings.PASSWORD_HASHERS),
        "shared_throttle_cache": "LocMemCache" not in settings.CACHES["default"]["BACKEND"] and "DummyCache" not in settings.CACHES["default"]["BACKEND"],
        "release_approved": False,
    }


PATTERNS = {
    "aws_access_key": re.compile(r"(?:AKIA|ASIA)[A-Z0-9]{16}"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "database_credentials": re.compile(r"(?:postgres(?:ql)?|mysql)://[^\s/:]+:[^\s@]+@", re.I),
}


def scan_text(text: str) -> list[dict]:
    # Only line number/category, never the matched value or full source line.
    return [{"line": number, "category": category} for number, line in enumerate(text.splitlines(), 1) for category, pattern in PATTERNS.items() if pattern.search(line)]
