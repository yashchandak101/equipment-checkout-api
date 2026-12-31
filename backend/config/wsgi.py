import os

from django.core.wsgi import get_wsgi_application

from common.tracing import start_tracing

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# Every worker of Gunicorn loads this file by itself, so each one gets its own.
start_tracing("api")

application = get_wsgi_application()
