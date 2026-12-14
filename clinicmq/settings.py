"""Django settings for the ClinicMQ project."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from clinicmq.lan import lan_ip

BASE_DIR = Path(__file__).resolve().parent.parent

# Values come from .env (not in Git). See .env.example for the names.
# override=True: .env wins over variables already in the shell (e.g. a stale copy
# that VS Code put into the terminal before .env was edited).
load_dotenv(BASE_DIR / ".env", override=True)


def env_list(name, default=""):
    """Comma-separated environment variable -> list of non-empty, trimmed items."""
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# Off unless DEBUG=True is set (the local .env sets it; Render does not).
DEBUG = os.environ.get("DEBUG", "False") == "True"

SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set the SECRET_KEY environment variable.")
    SECRET_KEY = "django-insecure-dev-only-change-me"

# Render sets RENDER_EXTERNAL_HOSTNAME to the service's address, e.g. clinicmq.onrender.com.
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "127.0.0.1,localhost")
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
# While developing, also accept this computer's current Wi-Fi address, so phones on the
# same Wi-Fi can open the QR links without editing .env each time the IP changes.
if DEBUG and (_ip := lan_ip()) and _ip not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_ip)

# Full origins (with https://) that may send forms, e.g. a custom domain.
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
if RENDER_EXTERNAL_HOSTNAME and f"https://{RENDER_EXTERNAL_HOSTNAME}" not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")

# Render ends HTTPS at its proxy and passes the original scheme in X-Forwarded-Proto,
# so request.is_secure() (used for password-reset links) is right behind it.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",  # ordinal (1st, 2nd), naturaltime
    # ClinicMQ apps
    "accounts",
    "patients",
    "queueing",
    "consultation",
    "pharmacy",
    "billing",
    "notifications",  # queue alert emails
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # serves collected static files under gunicorn
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "clinicmq.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

WSGI_APPLICATION = "clinicmq.wsgi.application"


# Database: Supabase Postgres. Values come from the DB_* environment variables (.env locally,
# the service's Environment settings on Render). Use Supabase's pooler host: the direct
# db.<ref>.supabase.co host is IPv6-only, which Render cannot reach.
DB_HOST = os.environ.get("DB_HOST", "")
DB_PORT = os.environ.get("DB_PORT")
DB_TRANSACTION_POOLER = DB_HOST.endswith(".pooler.supabase.com") and DB_PORT == "6543"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME"),
        "USER": os.environ.get("DB_USER"),
        "PASSWORD": os.environ.get("DB_PASSWORD"),
        "HOST": DB_HOST,
        "PORT": DB_PORT,
        "OPTIONS": {"sslmode": "require", "prepare_threshold": None},
        "CONN_MAX_AGE": 0,
        "DISABLE_SERVER_SIDE_CURSORS": DB_TRANSACTION_POOLER,
    }
}


# Auth
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.EmailBackend"]  # log in with email
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "home"

# Email (password reset). In development the email prints in the runserver terminal.
# For real sending, set EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend and EMAIL_* in .env.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "True") == "True"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "ClinicMQ <no-reply@clinicmq.local>")

# Forgot-password links expire after 30 minutes (the email says so).
PASSWORD_RESET_TIMEOUT = 1800
# The site's real domain for links in emails, e.g. clinicmq.onrender.com (no https://).
# Empty: the Render address if there is one, else the address the page was opened on.
SITE_DOMAIN = os.environ.get("SITE_DOMAIN", "").strip() or RENDER_EXTERNAL_HOSTNAME

# Queue alert emails (notifications/email_alerts.py) use the EMAIL_* settings above.
NOTIFY_ASYNC = True  # send in a background thread so pages never wait for the mail server

# Show the alert log lines (INFO and up) in the runserver terminal.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"notifications": {"handlers": ["console"], "level": "INFO"}},
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalization

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kuala_Lumpur"
USE_I18N = True
USE_TZ = True


# Static files

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # filled by collectstatic in build.sh

# WhiteNoise serves STATIC_ROOT with gzip/brotli copies. Not the Manifest variant: the
# {% asset %} tag already adds ?v=<mtime> for cache busting.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
