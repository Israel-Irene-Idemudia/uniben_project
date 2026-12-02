"""Prepare/run tests only on an operator-verified disposable PostgreSQL target.

No .env loading, provider network calls, extension installation, production
migrations or fallback to DATABASE_URL. --plan is offline; --execute requires
explicit isolation attestation. See docs/operations/release2.md before use.
"""
import argparse
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid
from urllib.parse import parse_qs, unquote, urlsplit


def configuration(env):
    if env.get("SKHOLAR_POSTGRES_ACK") != "isolated-disposable-synthetic":
        raise ValueError("Explicit isolated synthetic test acknowledgement is required.")
    try:
        parsed = urlsplit(env.get("SKHOLAR_TEST_POSTGRES_DSN", ""))
        query = parse_qs(parsed.query, strict_parsing=True)
        database = unquote(parsed.path.lstrip("/"))
        username = unquote(parsed.username or "")
        if (parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname or parsed.fragment
                or parsed.hostname != env.get("SKHOLAR_TEST_POSTGRES_HOST")
                or database != env.get("SKHOLAR_TEST_POSTGRES_DB")
                or not re.fullmatch(r"skholar_r2_test_[a-z0-9_]{1,32}", database)
                or not re.fullmatch(r"skholar_r2_test_[a-z0-9_]{1,32}", username)
                or not parsed.password or set(query)-{"sslmode"}):
            raise ValueError
        sslmode = query.get("sslmode", ["require"])
        if len(sslmode) != 1 or sslmode[0] not in {"require", "verify-ca", "verify-full"}:
            raise ValueError
        template = env.get("SKHOLAR_TEST_PGVECTOR_TEMPLATE")
        if template and not re.fullmatch(r"skholar_r2_template_[a-z0-9_]{1,24}", template):
            raise ValueError
        test = {"NAME": "skholar_r2_test_"+uuid.uuid4().hex[:16]}
        if template:
            test["TEMPLATE"] = template
        return {"ENGINE": "django.db.backends.postgresql", "HOST": parsed.hostname, "PORT": parsed.port or 5432,
            "NAME": database, "USER": username, "PASSWORD": unquote(parsed.password),
            "OPTIONS": {"sslmode": sslmode[0], "connect_timeout": 30}, "TEST": test}
    except (ValueError, TypeError):
        raise ValueError("Require a matching dedicated test host/database/role, password, approved TLS mode and optional isolated vector template.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--plan", action="store_true")
    action.add_argument("--execute", action="store_true")
    parser.add_argument("--with-pgvector", action="store_true")
    parser.add_argument("labels", nargs="*")
    args = parser.parse_args()
    try:
        database = configuration(os.environ)
    except ValueError as exc:
        print(str(exc))
        return 2
    if args.with_pgvector and "TEMPLATE" not in database["TEST"]:
        print("Vector testing requires a separately provisioned empty synthetic template with pgvector installed.")
        return 2
    if args.plan:
        print("Offline plan: explicit disposable PostgreSQL target; fresh random test database; no database contacted; no isolation or compatibility acceptance claimed.")
        return 0
    root = Path(__file__).resolve().parents[2]
    os.chdir(root)
    sys.path.insert(0, str(root))
    import decouple
    decouple.config = decouple.Config({})
    for key in re.findall(r"config\([\"']([A-Z_]+)", (root / "uniben_portal/settings.py").read_text(encoding="utf-8")):
        os.environ.pop(key, None)
    for key in ("EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD", "ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY",
                "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
        os.environ[key] = "validation-placeholder"
    for key in ("RENDER", "GROQ_API_KEY", "AI_GATEWAY_ENABLED", "AI_MODEL_REGISTRY", "AI_EMBEDDING_BACKEND", "AI_SPEECH_BACKEND", "AI_PGVECTOR_VALIDATED"):
        os.environ.pop(key, None)
    if args.with_pgvector:
        os.environ["AI_PGVECTOR_VALIDATED"] = "true"  # Test process only; not production configuration.
    os.environ["CORS_ALLOWED_ORIGINS"] = "http://localhost"
    os.environ["DJANGO_SETTINGS_MODULE"] = "uniben_portal.settings"
    sys.argv = ["manage.py", "test"]
    from django.conf import settings
    settings.DATABASES = {"default": database}
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher", *settings.PASSWORD_HASHERS]
    with tempfile.TemporaryDirectory(prefix="skholar-pg-test-media-") as media:
        settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": media}},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
        import django
        django.setup()
        from django.db import connection
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT rolsuper, rolcreatedb FROM pg_roles WHERE rolname = current_user")
                role = cursor.fetchone()
                cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'accounts_user')")
                has_student_tables = cursor.fetchone()[0]
                cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [database["TEST"]["NAME"]])
                collision = cursor.fetchone()
            if not role or role[0] or not role[1] or has_student_tables or collision:
                print("Unsafe test role/control database or test-name collision; no tests started.")
                return 2
        except Exception:
            print("PostgreSQL read-only preflight failed; no tests started. Inspect credentials/connectivity privately.")
            return 2
        connection.close()
        from django.core.management import call_command
        from unittest.mock import patch
        call_command("check")
        call_command("makemigrations", check=True, dry_run=True)
        with patch("socket.socket.connect", side_effect=RuntimeError("External network disabled during PostgreSQL tests")):
            call_command("test", *args.labels, interactive=False, keepdb=False, verbosity=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
