import asyncio
from urllib.parse import parse_qs

from channels.generic.websocket import AsyncWebsocketConsumer

from . import tickets
from .hub import Inbox, hub

NOT_ALLOWED = 4401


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
        while True:
            await self.send(text_data=await self.inbox.get())

    async def disconnect(self, code: int) -> None:
        if self.company_id is not None:
            self.sender.cancel()
            hub.leave(self.company_id, self.inbox)
