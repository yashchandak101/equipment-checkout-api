"""The same tools for other AI programs, such as Claude Code: https://modelcontextprotocol.io

A program connects with one of the company's API keys, and can do what that key may. There are no
buttons here. The program asks its own person before it changes something, and the hints on every
tool say which ones do. Whatever it does is in the history of the item, like everything else.

It runs in the live server, and keeps nothing between two requests. So there can be many of these,
and any of them can answer.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

import mcp_types as types
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import connection
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from pydantic import AnyHttpUrl
from starlette.applications import Starlette

from common.throttling import is_within
from companies.access import Access
from companies.authentication import access_with
from companies.tenancy import for_company, starting_from_nobody

from .tools import CannotUse, Outcome, Tool, Work, prepare, tools_for, use

logger = logging.getLogger(__name__)

PER_MINUTE = 120
INSTRUCTIONS = """\
Kitroom knows a company's equipment: what there is, who has it, when it's free, and how it works. \
Every item has a tag, and its name works too if there's only one. Days can be written as people \
say them, such as "friday 14:00". Times are in the time zone of the company. You act as the person \
who made the API key."""


def in_a_thread[**P, R](work: Callable[P, R]) -> Callable[P, Awaitable[R]]:
    """Django waits for the database, and a server for many connections must not."""

    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            with starting_from_nobody():
                return work(*args, **kwargs)
        finally:
            if not connection.in_atomic_block:  # Only tests are in one.
                connection.close()

    return sync_to_async(run, thread_sensitive=False)


class ApiKeys(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        access = await in_a_thread(access_with)(token)
        if access is None or access.api_key is None:
            return None
        return AccessToken(
            token=token,
            client_id=str(access.api_key.pk),
            scopes=sorted(access.permissions),
            claims={"access": access},
        )


def access_now() -> Access:
    """Whoever makes this request. The library has already refused the ones without a key."""
    token = get_access_token()
    assert token and token.claims  # noqa: S101
    access: Access = token.claims["access"]
    return access


async def list_tools(
    context: ServerRequestContext[Any], params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[describe(tool) for tool in tools_for(access_now())])


def describe(tool: Tool[Any]) -> types.Tool:
    return types.Tool(
        name=tool.name,
        title=tool.title,
        description=tool.description,
        input_schema=tool.schema,
        annotations=types.ToolAnnotations(
            title=tool.title,
            read_only_hint=not tool.changes,
            # Nothing gets lost: a booking can be made again, and an item taken again.
            destructive_hint=False,
            idempotent_hint=not tool.changes,
            open_world_hint=False,
        ),
    )


async def call_tool(
    context: ServerRequestContext[Any], params: types.CallToolRequestParams
) -> types.CallToolResult:
    access = access_now()
    outcome = await in_a_thread(run)(access, params.name, params.arguments or {})
    logger.info(
        "a program used a tool",
        extra={
            "tool": params.name,
            "ok": not outcome.is_error,
            "api_key_id": access.api_key and access.api_key.pk,
        },
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=outcome.text)],
        structured_content=outcome.data,
        is_error=outcome.is_error,
    )


def run(access: Access, name: str, arguments: dict[str, Any]) -> Outcome:
    if access.api_key and not is_within(f"mcp:{access.api_key.pk}", PER_MINUTE):
        return Outcome("That's too many at once. Wait a minute.", is_error=True)
    with for_company(access.company_id):
        try:
            tool, values = prepare(access, name, arguments)
        except CannotUse as problem:
            return Outcome(str(problem), is_error=True)
        return use(Work(access), tool, values)


server: Server[Any] = Server(
    "kitroom",
    title="Kitroom",
    description="Who has which equipment, when it's free, and how it works.",
    version="1.0",
    website_url=settings.WEB_URL,
    instructions=INSTRUCTIONS,
    on_list_tools=list_tools,
    on_call_tool=call_tool,
)


def application() -> Starlette:
    """Answers at /mcp."""
    return server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Any name may lead here, because nothing happens without a key.
        host="0.0.0.0",  # noqa: S104
        auth=AuthSettings(issuer_url=AnyHttpUrl(settings.PUBLIC_API_URL), resource_server_url=None),
        token_verifier=ApiKeys(),
    )
