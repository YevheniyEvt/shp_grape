"""
Django settings for the shp_grape project.

All environment-specific values are read from environment variables or the
`.env` file in the project root (see `.env.example`).
"""

from pathlib import Path

import environ
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _

from apps.core.monitoring import init_sentry
from apps.core.version import get_project_version

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CORS_ALLOWED_ORIGINS=(list, ["http://localhost:3000", "http://127.0.0.1:3000"]),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
# Salt of the key that encrypts secrets in the database (the SMTP password). Set a random value
# in production and never change it there, or the saved password becomes unreadable.
SALT_KEY = env("SALT_KEY", default="development-salt")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")


# Application definition

INSTALLED_APPS = [
    # modeltranslation and the admin theme must precede django.contrib.admin
    "modeltranslation",
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.import_export",
    "unfold.contrib.simple_history",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # Third-party
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "corsheaders",
    "imagekit",
    "import_export",
    "simple_history",
    "django_prose_editor",
    "solo",
    "django_tasks_db",
    # Local
    "apps.core",
    "apps.catalog",
    "apps.content",
    "apps.orders",
    "apps.inventory",
    "apps.notifications",
    # Must be last: deletes files of removed or replaced FileFields.
    "django_cleanup.apps.CleanupConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "apps.core.middleware.AdminLanguageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Records the admin user in the change history.
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "shp_grape.urls"
# Admin lives on a configurable path (use a non-obvious one in production).
ADMIN_URL = env("ADMIN_URL", default="admin/")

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

WSGI_APPLICATION = "shp_grape.wsgi.application"


# Database

DATABASES = {"default": env.db("DATABASE_URL")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalization
# Source strings (msgid) are written in English; Ukrainian is the default site language.

LANGUAGE_CODE = "uk"
LANGUAGES = [
    ("uk", _("Ukrainian")),
    ("en", _("English")),
]
# Native names shown in the language switcher regardless of the active language.
LANGUAGE_NATIVE_NAMES = {
    "uk": "Українська",
    "en": "English",
}
# The admin is used by the site owner and is always in Ukrainian.
ADMIN_LANGUAGE_CODE = "uk"
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Europe/Kyiv"
USE_I18N = True
USE_TZ = True

MODELTRANSLATION_DEFAULT_LANGUAGE = "uk"
MODELTRANSLATION_FALLBACK_LANGUAGES = ("uk",)


# Public address of the Next.js site: "View on site" links in the admin.
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000").rstrip("/")
# On-demand revalidation of cached pages (see apps/core/revalidation.py): the internal address
# of the Next.js server and a shared secret. Off while either is empty.
REVALIDATE_URL = env("REVALIDATE_URL", default="")
REVALIDATE_SECRET = env("REVALIDATE_SECRET", default="")


# Admin theme (django-unfold, see apps/core/admin_site.py)

UNFOLD = {
    "SITE_TITLE": _("Vineyard"),
    "SITE_HEADER": _("Vineyard"),
    "SITE_SYMBOL": "nutrition",
    "SITE_URL": FRONTEND_URL,
    "SITE_VERSION": "apps.core.admin_site.site_version",
    "DASHBOARD_CALLBACK": "apps.core.dashboard.dashboard_callback",
    "STYLES": [lambda request: static("core/admin.css")],
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": "apps.core.admin_site.navigation",
    },
    # Grape purple, as on the site.
    "COLORS": {
        "primary": {
            "50": "oklch(97.5% .012 310)",
            "100": "oklch(94.5% .028 310)",
            "200": "oklch(89% .058 310)",
            "300": "oklch(81% .1 310)",
            "400": "oklch(69% .15 310)",
            "500": "oklch(57% .17 310)",
            "600": "oklch(45% .16 310)",
            "700": "oklch(39% .14 310)",
            "800": "oklch(34% .12 310)",
            "900": "oklch(29% .1 310)",
            "950": "oklch(22% .08 310)",
        },
    },
}


# Static and media files

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = env.path("MEDIA_ROOT", default=BASE_DIR / "media")


# Image renditions are generated when a photo is saved, so serving URLs never touches storage.
IMAGEKIT_DEFAULT_CACHEFILE_STRATEGY = "imagekit.cachefiles.strategies.Optimistic"
IMAGEKIT_CACHEFILE_DIR = "cache"


# Cache (PostgreSQL table, see `createcachetable`): view-count throttling and similar counters.

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}


# Email
# The mailbox is set up in the admin (apps.notifications); until then emails go to the fallback
# backend (the console in development). Recipients of notifications are set in the admin too.

MAILERS = {
    "default": {
        "BACKEND": "apps.notifications.backend.SiteEmailBackend",
        "OPTIONS": {
            "fallback": env(
                "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
            ),
        },
    },
}
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Vineyard <noreply@localhost>")
# Public address of the Django site, used for admin links in notification emails.
BACKEND_URL = env("BACKEND_URL", default="http://127.0.0.1:8000")


# Background tasks (django.tasks): emails are sent outside the request. In development the
# immediate backend runs a task at once; production uses the database queue and
# `manage.py db_worker` (`just worker`).

TASKS = {
    "default": {
        "BACKEND": env("TASKS_BACKEND", default="django.tasks.backends.immediate.ImmediateBackend"),
    },
}


# Django REST Framework

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 24,
    "COERCE_DECIMAL_TO_STRING": False,
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    # Per-IP limits of the anonymous forms (ScopedRateThrottle, counters in the cache).
    "DEFAULT_THROTTLE_RATES": {
        "cart": "120/hour",
        "orders": "10/hour",
        "forms": "10/hour",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Vineyard API",
    "DESCRIPTION": "REST API of the vineyard website.",
    "VERSION": get_project_version(),
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {"ProductKindEnum": "apps.inventory.models.ProductKind"},
}


# CORS

CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")


# Monitoring (see apps/core/monitoring.py). Everything is off while the variables are empty.

SENTRY_DSN = env("SENTRY_DSN", default="")
SENTRY_ENVIRONMENT = env("SENTRY_ENVIRONMENT", default="development")
SENTRY_TRACES_SAMPLE_RATE = env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.1)
# Shared secret of the Sentry webhook relay (`X-Webhook-Secret` header); empty disables it.
SENTRY_WEBHOOK_SECRET = env("SENTRY_WEBHOOK_SECRET", default="")
# Service bot and chat for error alerts (not the customer bot of stage 11).
OPS_TELEGRAM_BOT_TOKEN = env("OPS_TELEGRAM_BOT_TOKEN", default="")
OPS_TELEGRAM_CHAT_ID = env("OPS_TELEGRAM_CHAT_ID", default="")

init_sentry(SENTRY_DSN, SENTRY_ENVIRONMENT, SENTRY_TRACES_SAMPLE_RATE)


# Logging: readable text in development, one JSON object per line in production
# (`LOG_FORMAT=json`). ERROR records also go to the service Telegram chat.

LOG_FORMAT = env("LOG_FORMAT", default="text")
LOG_LEVEL = env("LOG_LEVEL", default="INFO")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "text": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
        "json": {
            "()": "pythonjsonlogger.json.JsonFormatter",
            "fmt": "%(asctime)s %(levelname)s %(name)s %(message)s",
            "rename_fields": {"asctime": "time", "levelname": "level", "name": "logger"},
        },
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": LOG_FORMAT},
        "telegram": {"class": "apps.core.monitoring.TelegramAlertHandler"},
    },
    "root": {"handlers": ["console", "telegram"], "level": LOG_LEVEL},
    "loggers": {
        "django": {"handlers": ["console", "telegram"], "level": LOG_LEVEL, "propagate": False},
        # httpx logs request URLs at INFO, and Telegram Bot API URLs contain the bot token.
        "httpx": {"level": "WARNING"},
        # Every task start and finish is logged at INFO: too noisy for each email.
        "django.tasks": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
        # Dozens of INFO lines about glyphs per PDF.
        "fontTools": {"level": "WARNING"},
        # Bots probing with foreign Host headers are not worth an alert.
        "django.security.DisallowedHost": {"handlers": ["console"], "propagate": False},
    },
}
