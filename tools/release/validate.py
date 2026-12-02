"""Disposable SQLite validation without .env loading or shared DB access.

Usage: venv/Scripts/python tools/release/validate.py xp.tests.test_badges
       ... validate.py --migration xp badge_definitions
No network or shared-database acceptance evidence is supplied by this runner.
"""
import os
from pathlib import Path
import re
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
os.chdir(root)
sys.path.insert(0, str(root))
arguments = sys.argv[1:]
if arguments[:1] == ["--log"]:
    # Python owns the UTF-8 log so PowerShell does not turn harmless test
    # stderr into NativeCommandError records or change the process status.
    output = Path(arguments[1]).open("x", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = output
    arguments = arguments[2:]
import decouple
decouple.config = decouple.Config({})
for key in re.findall(r"config\([\"']([A-Z_]+)", (root / "uniben_portal/settings.py").read_text(encoding="utf-8")):
    os.environ.pop(key, None)
for key in ("EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD", "ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY",
            "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
    os.environ[key] = "validation-placeholder"
os.environ.pop("RENDER", None)
for key in ("GROQ_API_KEY", "AI_MODEL_REGISTRY", "AI_GATEWAY_ENABLED", "AI_EMBEDDING_BACKEND", "AI_SPEECH_BACKEND"):
    os.environ.pop(key, None)
os.environ["CORS_ALLOWED_ORIGINS"] = "http://localhost"
os.environ["DJANGO_SETTINGS_MODULE"] = "uniben_portal.settings"
sys.argv = ["manage.py", "test"]
from django.conf import settings
settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher", *settings.PASSWORD_HASHERS]
with tempfile.TemporaryDirectory(prefix="skholar-r2-media-") as media:
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": media}},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
    import django
    django.setup()
    from django.core.management import call_command
    call_command("check")
    if arguments[:1] == ["--migration"]:
        call_command("makemigrations", arguments[1], name=arguments[2])
    elif arguments[:1] == ["--api-inventory"]:
        # Resolve documented methods without HTTP requests or database access.
        from django.urls import resolve
        rows = re.findall(r"\| (GET|POST|PUT|PATCH|DELETE) \| `([^`]+)`", Path(arguments[1]).read_text(encoding="utf-8"))
        samples = {"scope": "department", "period": "season", "mode": "original", "category": "course",
                   "session_id": "00000000-0000-4000-8000-000000000001", "token": "synthetic-token", "key": "news:999999"}
        for method, template in rows:
            route = re.sub(r"\{([a-z_]+)\}", lambda match: samples.get(match.group(1), "999999"), template)
            callback = resolve(route).func
            view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            assert view and (callable(getattr(view, method.lower(), None)) or method.lower() in getattr(callback, "actions", {})), (method, template)
        assert rows, "No API inventory rows were found."
        print(f"Resolved {len(rows)} documented method/path contracts; no HTTP/database operation performed.")
    else:
        call_command("makemigrations", check=True, dry_run=True)
        from unittest.mock import patch
        with patch("socket.socket.connect", side_effect=RuntimeError("Network disabled in isolated validation")):
            call_command("test", *arguments, interactive=False, verbosity=1)
