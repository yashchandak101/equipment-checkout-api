"""Settings come from environment variables. `.env.example` lists all of them."""

import json
import os
from datetime import timedelta
from pathlib import Path

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
from kombu import Exchange, Queue

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def flag(name: str) -> bool:
    return os.environ.get(name, "0") == "1"


# --- Core -----------------------------------------------------------------
DEBUG = flag("DJANGO_DEBUG")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY, or DJANGO_DEBUG=1 on your own machine.")
    SECRET_KEY = "local-development-key-that-is-not-a-secret"  # noqa: S105

# The health check in the Dockerfile calls the API as "localhost", so that always works.
ALLOWED_HOSTS = ["localhost", *filter(None, os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(","))]
if DEBUG:
    ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    "common",
    "companies",
    "core",
    "events",
    "photos",
    "rentals",
    "money",
    "search",
    "tracking",
    "storeroom",
    "reports",
    "predictions",
    "documents",
    "assistant",
]

MIDDLEWARE = [
    "common.middleware.RequestContextMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "common.middleware.AdminScopeMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# --- PostgreSQL -----------------------------------------------------------
# Only PostgreSQL is supported: the booking rules rely on its row locks,
# partial unique indexes and exclusion constraints.
#
# Each process keeps its own pool, so the most connections the API can open is
# processes x POSTGRES_POOL_SIZE. The timeouts are off by default, because
# migrations and background jobs can run long. config/gunicorn.py turns them on
# for web requests.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "kitroom"),
        "USER": os.environ.get("POSTGRES_USER", "kitroom"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "kitroom"),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "sslmode": os.environ.get("POSTGRES_SSLMODE", "prefer"),
            "pool": {
                "min_size": 1,
                "max_size": int(os.environ.get("POSTGRES_POOL_SIZE", "4")),
                "timeout": 5,
            },
            "options": (
                f"-c statement_timeout={os.environ.get('POSTGRES_STATEMENT_TIMEOUT_MS', '0')}"
                f" -c lock_timeout={os.environ.get('POSTGRES_LOCK_TIMEOUT_MS', '0')}"
            ),
        },
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Redis ----------------------------------------------------------------
# Rate limits live in Redis so that every web process counts against the same
# total. The short timeouts keep a Redis outage from slowing requests down.
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": f"{REDIS_URL}/1",
        "OPTIONS": {"socket_connect_timeout": 0.5, "socket_timeout": 0.5},
    }
}

# --- Celery ---------------------------------------------------------------
# Redis is enough for a small installation. RabbitMQ keeps its queues on several disks, so they
# survive when a server dies: QUEUE_URL=amqp://name:password@host:5672//
CELERY_BROKER_URL = os.environ.get("QUEUE_URL") or f"{REDIS_URL}/0"
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
# The defaults would let an outage reach our users: no read timeout, so a frozen server
# blocks a request forever, and pauses of 2 and 4 seconds between retries.
CELERY_BROKER_TRANSPORT_OPTIONS: dict[str, float]
if CELERY_BROKER_URL.startswith("rediss://"):
    # Otherwise Celery would believe any certificate.
    CELERY_BROKER_USE_SSL = {"ssl_cert_reqs": "required"}
if CELERY_BROKER_URL.startswith("redis"):
    CELERY_BROKER_TRANSPORT_OPTIONS = {
        "socket_connect_timeout": 1,
        # This has to stay above the 1 second that idle workers wait for tasks.
        "socket_timeout": 2,
        "max_retries": 0,
    }
else:
    CELERY_BROKER_CONNECTION_TIMEOUT = 1
    CELERY_BROKER_TRANSPORT_OPTIONS = {
        # A frozen server costs three of these: one for the answer, and two to hang up.
        "read_timeout": 0.5,
        "write_timeout": 0.5,
        "max_retries": 0,
        # A task only counts as sent once RabbitMQ says that it has it.
        "confirm_publish": True,
    }
    CELERY_WORKER_DETECT_QUORUM_QUEUES = True
# Drawing a photo takes seconds, and a refund shouldn't have to wait behind a hundred of them.
CELERY_TASK_QUEUES = [
    Queue(
        name,
        Exchange("work", type="topic"),
        routing_key=name,
        # Several servers have a copy, and a majority of them has to confirm. Redis ignores this.
        queue_arguments={"x-queue-type": "quorum"},
    )
    for name in ("quick", "slow")
]
CELERY_TASK_DEFAULT_QUEUE = "quick"
CELERY_TASK_ROUTES = {
    "companies.*": {"queue": "slow"},
    "photos.*": {"queue": "slow"},
    "search.*": {"queue": "slow"},
    "common.tasks.*": {"queue": "slow"},
    "reports.*": {"queue": "slow"},
    "predictions.*": {"queue": "slow"},
    "documents.*": {"queue": "slow"},
    # Answers mostly wait for a language model, and nothing else should have to wait for that.
    "assistant.*": {"queue": "assistant"},
    "money.tasks.check_payouts": {"queue": "slow"},
    "tracking.tasks.prepare_history": {"queue": "slow"},
}
CELERY_TASK_IGNORE_RESULT = True
# A task goes back to the queue if its worker dies. Every task is safe to run twice.
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
# In kilobytes. Reports and predictions load large libraries. A process that has become too big
# finishes its task, and a new one takes its place.
CELERY_WORKER_MAX_MEMORY_PER_CHILD = 300_000
CELERY_TASK_SOFT_TIME_LIMIT = 90
CELERY_TASK_TIME_LIMIT = 120
CELERY_BEAT_SCHEDULE = {
    "flag-overdue-checkouts": {
        "task": "core.tasks.flag_overdue_checkouts",
        "schedule": timedelta(hours=1),
    },
    "release-uncollected-reservations": {
        "task": "core.tasks.release_uncollected_reservations",
        "schedule": timedelta(minutes=15),
    },
    "dispatch-webhooks": {
        "task": "events.tasks.dispatch_webhooks",
        "schedule": timedelta(seconds=15),
    },
    "update-search-index": {
        "task": "search.tasks.update_search_index",
        "schedule": timedelta(seconds=5),
        # A run that's late has nothing to add to the next one.
        "options": {"expires": 5},
    },
    "tell-gateways": {
        "task": "tracking.tasks.tell_gateways",
        "schedule": timedelta(seconds=15),
        "options": {"expires": 15},
    },
    "find-silent-trackers": {
        "task": "tracking.tasks.find_silent_trackers",
        "schedule": timedelta(minutes=5),
    },
    "prepare-history": {
        "task": "tracking.tasks.prepare_history",
        "schedule": timedelta(hours=12),
    },
    "clean-up": {"task": "common.tasks.clean_up", "schedule": timedelta(days=1)},
    "check-payments": {
        "task": "rentals.tasks.check_payments",
        "schedule": timedelta(minutes=5),
    },
    "release-unpaid-rentals": {
        "task": "rentals.tasks.release_unpaid",
        "schedule": timedelta(minutes=1),
    },
    "remind-customers": {
        "task": "rentals.tasks.remind_customers",
        "schedule": timedelta(hours=1),
    },
    "forget-old-ids": {
        "task": "rentals.tasks.forget_old_ids",
        "schedule": timedelta(hours=6),
    },
    "tell-who-is-late": {
        "task": "rentals.tasks.tell_who_is_late",
        "schedule": timedelta(hours=1),
    },
    "send-refunds": {
        "task": "money.tasks.send_due_refunds",
        "schedule": timedelta(minutes=1),
    },
    "check-payouts": {
        "task": "money.tasks.check_payouts",
        "schedule": crontab(hour=4, minute=10),
    },
    "look-after-questions": {
        "task": "assistant.tasks.look_after_turns",
        "schedule": timedelta(minutes=1),
    },
    "forget-old-conversations": {
        "task": "assistant.tasks.forget_old_conversations",
        "schedule": timedelta(hours=1),
    },
    "look-after-documents": {
        "task": "documents.tasks.look_after_documents",
        "schedule": timedelta(minutes=1),
    },
    "learn-who-is-late": {
        "task": "predictions.tasks.learn",
        "schedule": crontab(hour=20, minute=40),  # The middle of the night in India.
    },
    "write-missed-workbooks": {
        "task": "reports.tasks.write_missed_workbooks",
        "schedule": timedelta(minutes=1),
    },
    "send-monthly-reports": {
        "task": "reports.tasks.send_monthly_reports",
        "schedule": crontab(minute=20),
    },
    "forget-old-workbooks": {
        "task": "reports.tasks.forget_old_workbooks",
        "schedule": timedelta(days=1),
    },
    "tidy-photos": {"task": "photos.tasks.tidy_photos", "schedule": timedelta(minutes=5)},
    "erase-old-demos": {
        "task": "companies.tasks.erase_old_demos",
        "schedule": timedelta(minutes=30),
    },
}

# --- Webhooks -------------------------------------------------------------
# Every endpoint's signing secret is derived from this key. Changing it replaces them all.
WEBHOOK_SIGNING_KEY = os.environ.get("WEBHOOK_SIGNING_KEY", "")
if not WEBHOOK_SIGNING_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set WEBHOOK_SIGNING_KEY to a long random value.")
    WEBHOOK_SIGNING_KEY = "local-webhook-signing-key"
# Allows http:// and private addresses, so you can try webhooks on your own machine.
WEBHOOK_ALLOW_INTERNAL = flag("WEBHOOK_ALLOW_INTERNAL")

# --- Search ---------------------------------------------------------------------
# Elasticsearch or OpenSearch. Without one, PostgreSQL searches: no typing mistakes, no synonyms.
SEARCH_URL = os.environ.get("SEARCH_URL", "").rstrip("/")
# A server that knows what texts mean, such as http://ollama:11434/v1. Without it, documents are
# found by their words. The model has to be one whose numbers can be cut to 256.
EMBEDDINGS_URL = os.environ.get("EMBEDDINGS_URL", "").rstrip("/")
EMBEDDINGS_MODEL = os.environ.get("EMBEDDINGS_MODEL", "embeddinggemma")
EMBEDDINGS_KEY = os.environ.get("EMBEDDINGS_KEY", "")
# The assistant asks Claude first, if there's a key, and then any server that speaks OpenAI's
# language, such as http://ollama:11434/v1. With neither, a practice model answers a few kinds of
# questions. The options go into every request, such as {"reasoning_effort": "none"}.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
ANTHROPIC_OPTIONS = json.loads(os.environ.get("ANTHROPIC_OPTIONS") or "{}")
LLM_URL = os.environ.get("LLM_URL", "").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_KEY = os.environ.get("LLM_KEY", "")
LLM_OPTIONS = json.loads(os.environ.get("LLM_OPTIONS") or "{}")
# How long an answer may take. A model on a small computer needs more.
ASSISTANT_SECONDS = int(os.environ.get("ASSISTANT_SECONDS", "120"))
# What all questions of one company may use in a month, as the models count it.
ASSISTANT_TOKENS_PER_MONTH = int(os.environ.get("ASSISTANT_TOKENS_PER_MONTH", "2000000"))
SEARCH_INDEX = os.environ.get("SEARCH_INDEX", "kitroom")

# --- Tracking -------------------------------------------------------------------
# Trackers send positions to the gateway, and the gateway puts them into Kafka. Without Kafka,
# there's no map.
KAFKA_SERVERS = os.environ.get("KAFKA_SERVERS", "")
KAFKA_COPIES = int(os.environ.get("KAFKA_COPIES", "1"))
KAFKA_TLS = flag("KAFKA_TLS")
# A file, if Kafka's certificate comes from an authority of your own.
KAFKA_CA = os.environ.get("KAFKA_CA") or "probe"
# Consumers have no web server, so Prometheus needs a port to ask them. 0 switches it off.
CONSUMER_METRICS_PORT = int(os.environ.get("CONSUMER_METRICS_PORT", "0"))
# Where trackers reach the gateway, for the instructions that come with a new key.
GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://localhost:8080").rstrip("/")
# Where old positions are kept. Without Cassandra, in PostgreSQL.
CASSANDRA_HOSTS = [host for host in os.environ.get("CASSANDRA_HOSTS", "").split(",") if host]
CASSANDRA_DATACENTER = os.environ.get("CASSANDRA_DATACENTER", "datacenter1")
CASSANDRA_KEYSPACE = os.environ.get("CASSANDRA_KEYSPACE", "kitroom")
CASSANDRA_COPIES = int(os.environ.get("CASSANDRA_COPIES", "3"))
CASSANDRA_USER = os.environ.get("CASSANDRA_USER", "")
CASSANDRA_PASSWORD = os.environ.get("CASSANDRA_PASSWORD", "")

# --- Payments ---------------------------------------------------------------
# Lets every company use the practice bank, which moves no real money. Demos always do.
PRACTICE_PAYMENTS = flag("PRACTICE_PAYMENTS")
if PRACTICE_PAYMENTS and not DEBUG:
    raise ImproperlyConfigured("The practice bank would hand out real items for no money.")
# Seals companies' payment keys, see common/sealing.py.
SECRETS_KEYS = [key for key in os.environ.get("SECRETS_KEYS", "").split(",") if key]
if not SECRETS_KEYS:
    if not DEBUG:
        raise ImproperlyConfigured("Set SECRETS_KEYS to a key from Fernet.generate_key().")
    SECRETS_KEYS = ["bG9jYWwtc2VhbGluZy1rZXktMzItYnl0ZXMtbG9uZyE="]

# --- Photos ---------------------------------------------------------------
# On AWS, leave S3_ENDPOINT_URL empty and give the server a role that may use the bucket.
PHOTOS_BUCKET = os.environ.get("PHOTOS_BUCKET", "kitroom-photos" if DEBUG else "")
if not PHOTOS_BUCKET:
    raise ImproperlyConfigured("Set PHOTOS_BUCKET to the bucket that photos are kept in.")
AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL") or None
# Where browsers and phones find the same storage, if that's a different address.
S3_PUBLIC_URL = os.environ.get("S3_PUBLIC_URL") or S3_ENDPOINT_URL

# --- Sign-in --------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
# People sign in with short-lived JWTs. Other programs use API keys, see companies/.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

# How long the link for a new password works.
PASSWORD_RESET_TIMEOUT = 60 * 60
# Anyone can sign up with someone else's email. So until an owner has shown that theirs is real,
# nothing is sent to other people in their name.
CONFIRM_EMAILS = not DEBUG or flag("CONFIRM_EMAILS")

# Gives anyone a demo company of their own, for a day.
DEMO_COMPANIES = flag("DEMO_COMPANIES")

# --- API ------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "companies.authentication.ApiKeyAuthentication",
        "companies.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "common.pagination.CursorPages",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "common.errors.handle_exception",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # Without this, a client could dodge the per-address limits with a made-up
    # X-Forwarded-For header.
    "NUM_PROXIES": int(os.environ.get("TRUSTED_PROXIES", "0")),
    "DEFAULT_THROTTLE_CLASSES": [
        "common.throttling.UserThrottle",
        "common.throttling.CompanyThrottle",
        "common.throttling.AnonThrottle",
        "common.throttling.ScopedThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "user": "300/minute",
        "company": "6000/minute",
        "anon": "30/minute",
        "checkout-create": "20/minute",
        # From one address. A large office shares one, so it may need more.
        "sign-in": f"{os.environ.get('SIGN_INS_PER_MINUTE', '10')}/minute",
        "account": "20/minute",
        "invite": "30/hour",
        "photo": "60/minute",
        "shop": "600/minute",
        # One page of a shop shows dozens.
        "shop-photo": "6000/minute",
        "rent": f"{os.environ.get('RENTALS_PER_HOUR', '20')}/hour",
        "demo": f"{os.environ.get('DEMOS_PER_HOUR', '5')}/hour",
        "ask": f"{os.environ.get('QUESTIONS_PER_HOUR', '60')}/hour",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Kitroom API",
    "DESCRIPTION": "Tracks a company's equipment: who has it, who booked it and what's late.",
    "VERSION": "3.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # What you send and what you get back are separate types, so clients know what's always there.
    "COMPONENT_SPLIT_REQUEST": True,
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "common.schema.answers_are_complete",
    ],
    "ENUM_NAME_OVERRIDES": {
        "AssetStatus": "core.models.Asset.Status",
        "ReservationStatus": "core.models.Reservation.Status",
        "DeliveryStatus": "events.models.WebhookDelivery.Status",
        "EventType": "events.models.Event.Type",
        "Role": "companies.roles.Role",
        "Permission": "companies.roles.Can",
        "Shape": "core.shapes.Shape",
        "PhotoMoment": "photos.models.Photo.Moment",
        "PhotoStatus": "photos.models.Photo.Status",
        "RentalStatus": "rentals.models.Rental.Status",
        "PaymentStatus": "money.models.Payment.Status",
        "PaymentPurpose": "money.models.Payment.Purpose",
        "PaymentProvider": "money.models.Provider",
        "ByHand": "money.models.BY_HAND_CHOICES",
        "RefundStatus": "money.models.Refund.Status",
        "RefundReason": "money.models.Refund.Reason",
        "Account": "money.models.Account",
        "EntryKind": "money.models.Entry.Kind",
        "CashChangeKind": "money.models.CashChange.Kind",
        "CashMoveKind": "money.models.CASH_MOVES",
        "MismatchKind": "money.models.Mismatch.Kind",
        "State": "rentals.states.State",
        "IdKind": "rentals.models.IdKind",
        "ContactWay": "rentals.models.Contact.Way",
        "SearchKind": "search.models.Kind",
        "ZoneKind": "tracking.models.Zone.Kind",
        "AlertKind": "tracking.models.Alert.Kind",
    },
}

# --- Email and links -------------------------------------------------------
# Where the web app is, for links in emails.
WEB_URL = os.environ.get("WEB_URL", "http://localhost:3000").rstrip("/")
# Where other systems reach this API, such as the payment provider with its messages.
PUBLIC_API_URL = os.environ.get("PUBLIC_API_URL", "http://localhost:8000").rstrip("/")
DEFAULT_FROM_EMAIL = os.environ.get("EMAIL_FROM", "Kitroom <hello@localhost>")
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": os.environ.get("EMAIL_HOST", ""),
            "port": int(os.environ.get("EMAIL_PORT", "587")),
            "username": os.environ.get("EMAIL_USER", ""),
            "password": os.environ.get("EMAIL_PASSWORD", ""),
            # Only a mailbox on your own machine gets them without encryption.
            "use_tls": not (DEBUG and os.environ.get("EMAIL_TLS") == "0"),
            "timeout": 10,
        },
    }
}
if not os.environ.get("EMAIL_HOST"):
    if not DEBUG:
        raise ImproperlyConfigured("Set EMAIL_HOST, so that people get their invitations.")
    # On your own machine, emails are printed in the log.
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}

# --- Logs -----------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "common.logs.JsonFormatter"},
        "text": {"()": "common.logs.TextFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": os.environ.get("LOG_FORMAT", "text" if DEBUG else "json"),
        }
    },
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    # Refused requests are in the access log already. Crashes still get logged in full.
    "loggers": {"django.request": {"level": "ERROR"}, "botocore": {"level": "WARNING"}},
}

# --- Metrics --------------------------------------------------------------
# Prometheus sends this as a bearer token. Without it, /metrics only works in debug mode.
METRICS_TOKEN = os.environ.get("METRICS_TOKEN", "")

# --- HTTPS ----------------------------------------------------------------
# Turn this on when a proxy or load balancer handles TLS in front of the API.
# It's separate from DEBUG so the local Docker stack can use plain HTTP.
if flag("DJANGO_ENFORCE_HTTPS"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    # Kubernetes and Prometheus ask from inside, where nothing else is encrypted either.
    SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/", r"^metrics$"]
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
