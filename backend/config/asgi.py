"""The live server: WebSockets only. The API itself runs under Gunicorn, see wsgi.py."""

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

from common.tracing import start_tracing

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
start_tracing("live")
django_application = get_asgi_application()

from live.routing import websocket_urlpatterns  # noqa: E402  (needs Django to be ready)

application = ProtocolTypeRouter(
    {"http": django_application, "websocket": URLRouter(websocket_urlpatterns)}
)
