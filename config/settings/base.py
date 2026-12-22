"""Settings shared by every environment.

Values that differ between machines come from environment variables
(see config/env.py and .env.example).
"""

from pathlib import Path

from django.utils.csp import CSP
from django.utils.translation import gettext_lazy as _

from config.env import env, load_env_file

BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_env_file(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")

DEBUG = False

ALLOWED_HOSTS: list[str] = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    # For its clearsessions command only: the sessions live in accounts' own
    # table (SESSION_ENGINE below), so Django's own table stays empty.
    "django.contrib.sessions",
    "django.contrib.humanize",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Our apps, each on its floor (docs/ARCHITECTURE.md).
    "apps.core",
    "apps.workshops",
    "apps.accounts",
    "apps.audit",
    "apps.staff",
    "apps.vehicles",
    "apps.inventory",
    "apps.suppliers",
    "apps.jobs",
    "apps.billing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page needs sign-in, unless its view is marked @login_not_required.
    # Django's own, which also says when a change was not saved (SIGN-38).
    "apps.accounts.middleware.SignInRequiredMiddleware",
    # Every page needs a workshop that may work now, unless its view is marked
    # @workshop_not_required (ADR-0023).
    "apps.accounts.middleware.WorkshopMiddleware",
    # A signed-in page is never kept by the browser, so Back after signing out
    # shows nothing private (v1's lesson).
    "apps.accounts.middleware.NoStoreMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Only our own server may send scripts, styles, pictures and fonts, and no
# inline script or style runs, so a script slipped into a page cannot run.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "img-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}

AUTH_USER_MODEL = "accounts.User"

# The one way to sign in, in place of Django's own (ADR-0025). Being the only
# one, it guards every way in: our page, the Django admin's page, the tests.
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.SignInBackend"]

# The sign-in page. An address, not a name, so it also works in a test with
# its own addresses.
LOGIN_URL = "/sign-in/"

# Signed in until 40 days after the last visit (v1, the owners' choice):
# each visit starts the 40 days again, and closing the browser signs nobody
# out (SIGN-36, SIGN-37).
SESSION_COOKIE_AGE = 60 * 60 * 24 * 40
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# Django's database sessions, each kept as a Device with its login, so the owners
# see every signed-in device and Remove can end one (ADR-0027).
SESSION_ENGINE = "apps.accounts.sessions"

# The most a form may send, its files left out: Django refuses more before any page reads it. A
# job card with 60 long concerns and 60 long jobs sends 73 KB (measured 2026-12-22), and in
# Malayalam letters up to nine times that, so no real form comes near it.
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

# Our models get a UUID7 key from apps/core/models.py (ADR-0022). This is
# only for the tables Django makes itself, like its many-to-many link tables.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # The base layout, shared components and state pages; each app keeps
        # its own pages in its templates folder.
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

WSGI_APPLICATION = "config.wsgi.application"

# PostgreSQL 18 everywhere (ADR-0019).
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-in"

# English only until a second language is wanted (ADR-0015).
LANGUAGES = [("en", _("English"))]

LOCALE_PATHS = [BASE_DIR / "locale"]

# Indian dates and numbers on every screen: Django has no formats of its own for
# Indian English (docs/DESIGN.md).
FORMAT_MODULE_PATH = ["apps.core.formats"]

# India time for every date the system shows or stores as "today".
TIME_ZONE = "Asia/Kolkata"

USE_I18N = True

USE_TZ = True

STATIC_URL = "static/"

# The design system (ADR-0017), icons (ADR-0018) and shared JS; each app keeps
# its own page files in its static folder.
STATICFILES_DIRS = [BASE_DIR / "static"]

# Each machine sets its own mailer (local.py, test.py, production later).
# Here there is none, so a machine that forgets cannot send mail, nor print
# owners' sign-in codes into its logs.
MAILERS: dict[str, dict] = {}
