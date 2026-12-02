
"""
Django settings for uniben_portal project.
Clean version (Render + Cloudinary + PostgreSQL)
"""

import os
import sys
from pathlib import Path
import dj_database_url
import cloudinary
import cloudinary.uploader
import cloudinary.api
from decouple import config
from datetime import timedelta

# =========================
# 📁 BASE DIRECTORY
# =========================
BASE_DIR = Path(__file__).resolve().parent.parent


# =========================
# 🔐 SECURITY SETTINGS
# =========================
SECRET_KEY = config("SECRET_KEY", default="django-insecure-dev-secret")
DEBUG = config("DEBUG", default=False, cast=bool)

# Increase max upload size to 100MB
DATA_UPLOAD_MAX_MEMORY_SIZE = 104857600
FILE_UPLOAD_MAX_MEMORY_SIZE = 104857600

ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")
ALLOWED_HOSTS += ["skholar.onrender.com", "skholar.site", "www.skholar.site", "api.skholar.site"]


# =========================
# 🧩 INSTALLED APPS
# =========================
INSTALLED_APPS = [
    # Django Core Apps
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-Party Apps
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'cloudinary',
    'cloudinary_storage',
    'anymail',
    'django_rest_passwordreset',

    # Local Apps
    'accounts.apps.AccountsConfig',
    'api',
    'core',
    'cbt',
    'course',
    'events',
    'materials.apps.MaterialsConfig',
    'news',
    'notifications',
    'aiassistant',
    'app_analytics',
    'rewards',
    'common.apps.CommonConfig',
    'xp.apps.XpConfig',
    'seasons.apps.SeasonsConfig',
    'leaderboards.apps.LeaderboardsConfig',
    'quests.apps.QuestsConfig',
    'classrooms',
]


# =========================
# ⚙️ MIDDLEWARE
# =========================
MIDDLEWARE = [
    "common.middleware.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# =========================
# 🧭 URL + WSGI
# =========================
ROOT_URLCONF = "uniben_portal.urls"
WSGI_APPLICATION = "uniben_portal.wsgi.application"


# =========================
# 🎨 TEMPLATES
# =========================
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(BASE_DIR, 'templates')],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# =========================
import sys
IS_TESTING = os.environ.get('SKHOLAR_TRANSFER_LOCAL') == '1' or 'test' in sys.argv or any('test' in arg for arg in sys.argv)

if IS_TESTING:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "test_db.sqlite3",
        }
    }
elif config('DATABASE_URL', default=None):
    DATABASES = {
        'default': dj_database_url.config()
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# =========================
# 🧾 AUTH & PERMISSIONS
# =========================
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

AUTHENTICATION_BACKENDS = [
    'accounts.backends.EmailOrUsernameBackend',
    'django.contrib.auth.backends.ModelBackend',
]


# =========================
#  JWT & REST FRAMEWORK
# =========================
from corsheaders.defaults import default_headers

# Add retry/trace/audio headers without expanding origins or credentials.
CORS_ALLOW_HEADERS = (*default_headers, 'idempotency-key', 'x-request-id', 'range')
CORS_EXPOSE_HEADERS = ['X-Request-ID', 'Retry-After', 'Idempotent-Replayed', 'Accept-Ranges', 'Content-Range']

CORS_ALLOWED_ORIGINS = config('CORS_ALLOWED_ORIGINS', default="").split(',')
CORS_ALLOWED_ORIGINS += [
    "https://skholar.site",
    "https://www.skholar.site",
    "http://localhost:8080",
    "http://localhost:3000",
    "http://127.0.0.1:8080",
    "http://127.0.0.1:3000",
]

# =========================
# 🛡️ CSRF SETTINGS (REQUIRED FOR POST REQUESTS)
# =========================
CSRF_TRUSTED_ORIGINS = [
    "https://skholar.site",
    "https://www.skholar.site",
    "http://localhost:8080",
    "http://localhost:3000",
    "http://127.0.0.1:8080",
    "http://127.0.0.1:3000",
]

# Allow any localhost port for local development (Flutter uses random ports)
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://localhost:\d+$",
    r"^http://127\.0\.0\.1:\d+$",
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),  # 15 minutes - secure, short-lived
    'REFRESH_TOKEN_LIFETIME': timedelta(days=30),  # 30 days - good UX
    'ROTATE_REFRESH_TOKENS': True, # Enable rotation
    'BLACKLIST_AFTER_ROTATION': True,
}

# =========================
# 📦 STATIC & MEDIA (Render)
# =========================
STATIC_URL = "/static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
STATICFILES_DIRS = [os.path.join(BASE_DIR, "static")]
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# SECURITY: without MEDIA_ROOT, Django's default is "" (the working directory),
# and the /media/ route in urls.py would serve project source files.
# Pin it to a dedicated folder that holds nothing but uploads.
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# =========================
# ✉️ EMAIL CONFIGURATION (ZOHO SMTP)
# =========================
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.zoho.com"
EMAIL_PORT = 465
EMAIL_USE_TLS = False
EMAIL_USE_SSL = True
EMAIL_HOST_USER = config("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD")
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="Skholar <theproblemsolvers@skholar.site>")


# =========================
# 🔑 PASSWORD RESET CONFIGURATION
# =========================
DJANGO_REST_PASSWORDRESET = {
    'EMAIL_TEMPLATE': 'reset_password.html',
    'TOKEN_GENERATOR_CLASS': 'accounts.token_generator.NumericTokenGenerator',
}

# Reset codes are only 5 digits, so they must be short-lived (F9). Hours, as a float.
DJANGO_REST_MULTITOKENAUTH_RESET_TOKEN_EXPIRY_TIME = 0.25

# =========================
# 🕒 LOCALIZATION
# =========================
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# =========================
# 🔔 NOTIFICATIONS / OTHERS
# =========================
ONESIGNAL_APP_ID = config("ONESIGNAL_APP_ID")
ONESIGNAL_REST_API_KEY = config("ONESIGNAL_REST_API_KEY")

DEEPSEEK_API_KEY = config("DEEPSEEK_API_KEY", default="")

# Hugging Face API for Lumora AI
HUGGINGFACE_API_KEY = config("HUGGINGFACE_API_KEY", default="")

# Groq API for Lumora AI (Primary AI Engine)
GROQ_API_KEY = config("GROQ_API_KEY", default="") 

# =========================
# 🤖 AWS BEDROCK AI CONFIGURATION
# =========================
AWS_ACCESS_KEY_ID = config("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = config("AWS_SECRET_ACCESS_KEY", default="")
AWS_REGION_NAME = config("AWS_REGION_NAME", default="us-east-1")

AWS_BEDROCK_NORMAL_MODEL = "amazon.nova-lite-v1:0"
AWS_BEDROCK_DEEP_STUDY_MODEL = "amazon.nova-pro-v1:0"


# =========================
# 🪵 LOGGING
# =========================
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "common.request_context.RequestIDFilter"},
    },
    "formatters": {
        "with_request_id": {
            "format": "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": sys.stdout,
            "filters": ["request_id"],
            "formatter": "with_request_id",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "DEBUG",
    },
}


# =========================
# ☁️ CLOUDINARY CONFIGURATION
# =========================
CLOUDINARY_STORAGE = {
    'CLOUD_NAME': config('CLOUDINARY_CLOUD_NAME'),
    'API_KEY': config('CLOUDINARY_API_KEY'),
    'API_SECRET': config('CLOUDINARY_API_SECRET'),
}

cloudinary.config(
    cloud_name=config('CLOUDINARY_CLOUD_NAME'),
    api_key=config('CLOUDINARY_API_KEY'),
    api_secret=config('CLOUDINARY_API_SECRET'),
    secure=True
)

import sys
IS_TESTING = os.environ.get('SKHOLAR_TRANSFER_LOCAL') == '1' or 'test' in sys.argv or any('test' in arg for arg in sys.argv)

if IS_TESTING:
    DEFAULT_FILE_STORAGE = 'django.core.files.storage.FileSystemStorage'
    print("Test mode detected: Using FileSystemStorage")
else:
    DEFAULT_FILE_STORAGE = 'cloudinary_storage.storage.MediaCloudinaryStorage'

    print("Cloudinary successfully configured for:", CLOUDINARY_STORAGE['CLOUD_NAME'])

    # =========================
    # ⚙️ FORCE DJANGO TO USE CLOUDINARY STORAGE
    # =========================
    from importlib import import_module
    from django.core.files import storage as storage_module

    try:
        # Clear cached storages if Django 5.1+ (they cause fallback to FileSystem)
        if hasattr(storage_module, 'storages'):
            storage_module.storages._storages.clear()

        # Manually force default_storage to Cloudinary
        module_path, class_name = DEFAULT_FILE_STORAGE.rsplit('.', 1)
        storage_class = getattr(import_module(module_path), class_name)
        storage_module.default_storage = storage_class()

        print("Default storage manually switched to:", storage_module.default_storage.__class__)
    except Exception as e:
        print("Cloudinary setup issue:", e)


# Provision separately; rotation requires an identity-fingerprint migration.
STUDENT_VERIFICATION_HASH_KEY = config("STUDENT_VERIFICATION_HASH_KEY", default="")
