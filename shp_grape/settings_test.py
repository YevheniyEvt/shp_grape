"""Settings for the test suite: fast, isolated, no external side effects."""

from shp_grape.settings import *  # noqa: F403

DEBUG = False

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Django's test setup replaces MAILERS with locmem; tests of the site backend enable it.

# Tasks run at once, so emails land in `mail.outbox` right after the commit.
TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend"}}

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}

# Tests never call the frontend.
REVALIDATE_URL = ""
REVALIDATE_SECRET = ""

# Monitoring is off in tests; tests that need it override these settings.
SENTRY_DSN = ""
SENTRY_WEBHOOK_SECRET = ""
OPS_TELEGRAM_BOT_TOKEN = ""
OPS_TELEGRAM_CHAT_ID = ""
