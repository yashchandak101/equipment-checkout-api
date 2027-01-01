import asyncio
import random
from contextlib import suppress
from urllib.parse import parse_qs

from channels.generic.websocket import AsyncWebsocketConsumer

from . import tickets
from .hub import Inbox, hub

NOT_ALLOWED = 4401
COME_BACK = 1012
# Nothing tells an open connection that someone signed out everywhere, or left the company. So each
# one ends after a while, and the page asks the API for a new ticket. They don't all end at the
# same moment, because the whole company may have come in the same one.
LIFETIME = (20 * 60, 30 * 60)


class LiveConsumer(AsyncWebsocketConsumer):
    """Sends a company's changes to one open screen. It ignores whatever the screen sends."""

    company_id: int | None = None
    inbox: Inbox
    sender: asyncio.Task[None]

    async def connect(self) -> None:
        query = parse_qs(self.scope["query_string"].decode())
        company_id = tickets.company_of(query.get("ticket", [""])[0])
        await self.accept()
        if company_id is None:
            # Closing before accepting would hide the reason from the browser.
            await self.close(NOT_ALLOWED)
            return
        self.company_id = company_id
        self.inbox = hub.join(company_id)
        self.sender = asyncio.create_task(self.forward())

    async def forward(self) -> None:
        with suppress(TimeoutError):
            async with asyncio.timeout(random.uniform(*LIFETIME)):  # noqa: S311
                while True:
                    await self.send(text_data=await self.inbox.get())
        await self.close(COME_BACK)

    async def disconnect(self, code: int) -> None:
        if self.company_id is not None:
            self.sender.cancel()
            hub.leave(self.company_id, self.inbox)
