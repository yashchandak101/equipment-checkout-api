"""One Redis subscription per process, shared by every open screen on it."""

import asyncio
import contextlib
import logging
from collections import defaultdict

from django.conf import settings
from prometheus_client import Counter, Gauge
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .announce import CHANNEL

logger = logging.getLogger(__name__)

# Tells a screen to load everything again, because it may have missed something.
REFRESH = '{"type": "refresh"}'
# A screen that can't keep up is this many messages behind at most.
BACKLOG = 100

SCREENS = Gauge("live_screens", "Open screens that hear about changes")
MESSAGES = Counter("live_messages_total", "Messages for open screens")

Inbox = asyncio.Queue[str]


class Hub:
    def __init__(self) -> None:
        self.inboxes: defaultdict[int, set[Inbox]] = defaultdict(set)
        self.listener: asyncio.Task[None] | None = None

    def join(self, company_id: int) -> Inbox:
        inbox: Inbox = asyncio.Queue(BACKLOG)
        self.inboxes[company_id].add(inbox)
        SCREENS.inc()
        if self.listener is None or self.listener.done():
            self.listener = asyncio.create_task(self.listen())
        return inbox

    def leave(self, company_id: int, inbox: Inbox) -> None:
        self.inboxes[company_id].discard(inbox)
        SCREENS.dec()
        if not self.inboxes[company_id]:
            del self.inboxes[company_id]
        if not self.inboxes and self.listener:
            self.listener.cancel()
            self.listener = None

    def deliver(self, company_id: int, message: str) -> None:
        for inbox in self.inboxes.get(company_id, ()):
            if inbox.full():
                # Falling further behind helps nobody. Drop it all and say "load again".
                while not inbox.empty():
                    inbox.get_nowait()
                message = REFRESH
            inbox.put_nowait(message)
            MESSAGES.inc()

    async def listen(self) -> None:
        wait = 0.0
        while True:
            await asyncio.sleep(wait)
            try:
                async with (
                    Redis.from_url(
                        f"{settings.REDIS_URL}/0",
                        socket_connect_timeout=2,
                        health_check_interval=15,
                    ) as redis,
                    redis.pubsub(ignore_subscribe_messages=True) as subscription,
                ):
                    await subscription.psubscribe(f"{CHANNEL}*")
                    if wait:
                        # Redis was away, and pub/sub doesn't keep messages.
                        for company_id in list(self.inboxes):
                            self.deliver(company_id, REFRESH)
                    wait = 0.0
                    while True:
                        message = await subscription.get_message(timeout=5)
                        if message is None:
                            # Nothing for a while. This finds out if Redis is still there.
                            await subscription.ping()
                            continue
                        if message["type"] != "pmessage":
                            continue  # The answer to that ping.
                        company_id = message["channel"].decode().removeprefix(CHANNEL)
                        self.deliver(int(company_id), message["data"].decode())
            except (RedisError, OSError) as error:
                wait = min(max(wait * 2, 0.5), 10)
                logger.warning("live updates lost Redis", extra={"error": str(error), "wait": wait})

    async def close(self) -> None:
        if self.listener:
            self.listener.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.listener


hub = Hub()
