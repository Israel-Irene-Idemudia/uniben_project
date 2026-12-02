"""Local synthetic development settings. No live database, mail or upload providers."""
from pathlib import Path
from secrets import token_urlsafe
from os import environ
import decouple

# Ignore real environment files and shared configuration in this profile.
decouple.config = decouple.Config({})
from unittest.mock import patch

keys = ("DATABASE_URL", "SECRET_KEY", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD",
        "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET",
        "ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY")
dummy = {key: "" if key == "DATABASE_URL" else "synthetic" for key in keys}
dummy["SKHOLAR_TRANSFER_LOCAL"] = "1"
provider_prefixes = ("AI_", "AWS_", "CLOUDINARY_", "DEEPSEEK_", "EMAIL_", "GROQ_",
                     "HUGGINGFACE_", "ONESIGNAL_", "OPENAI_", "RENDER", "STUDENT_VERIFICATION_")
for key in tuple(environ):
    if key in keys or key.startswith(provider_prefixes):
        environ.pop(key, None)
with patch.dict(environ, dummy, clear=True):
    from .settings import *

DEBUG = True
TRANSFER_LOCAL = True
SECRET_KEY = token_urlsafe(48)
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
CORS_ALLOWED_ORIGINS = ["http://localhost:3100", "http://127.0.0.1:3100"]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": Path(BASE_DIR) / ".transfer-local.sqlite3"}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
MEDIA_ROOT = Path(BASE_DIR) / ".transfer-local-media"
STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.core.files.storage.StaticFilesStorage"}}
SECURE_SSL_REDIRECT = False
