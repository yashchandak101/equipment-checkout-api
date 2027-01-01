"""The live server: open screens over WebSockets, and AI programs over MCP. The API itself runs
under Gunicorn, see wsgi.py."""

import os
from typing import Any

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

from common.tracing import start_tracing

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
start_tracing("live")
django_application = get_asgi_application()

# These need Django to be ready.
from assistant.mcp_server import application as mcp_application  # noqa: E402
from live.routing import websocket_urlpatterns  # noqa: E402

for_programs = mcp_application()


async def http(scope: Any, receive: Any, send: Any) -> None:
    """Django answers Prometheus and the health checks."""
    answers = for_programs if scope["path"] == "/mcp" else django_application
    await answers(scope, receive, send)


application = ProtocolTypeRouter(
    {
        "http": http,
        "websocket": URLRouter(websocket_urlpatterns),
        # Starts and stops with the server.
        "lifespan": for_programs,
    }
)
