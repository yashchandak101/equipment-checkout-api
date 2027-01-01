"""Live updates, through a real Redis and a real WebSocket."""

import asyncio
import json

import pytest
import redis
from asgiref.testing import ApplicationCommunicator
from django.conf import settings
from django.db import transaction

from config.asgi import application
from events.models import Event
from events.services import new_event, record
from live import announce, consumers, tickets
from live.consumers import NOT_ALLOWED
from live.hub import BACKLOG, Hub, hub

from .factories import api, in_days, make_asset, make_company, make_member


class Screen:
    """A browser's side of a WebSocket."""

    def __init__(self, ticket):
        scope = {
            "type": "websocket",
            "path": "/ws/live/",
            "query_string": f"ticket={ticket}".encode(),
            "headers": [],
            "subprotocols": [],
        }
        self.wire = ApplicationCommunicator(application, scope)

    async def connect(self):
        await self.wire.send_input({"type": "websocket.connect"})
        assert (await self.wire.receive_output())["type"] == "websocket.accept"

    async def receive(self):
        return await self.wire.receive_output(timeout=2)

    async def disconnect(self):
        await self.wire.send_input({"type": "websocket.disconnect", "code": 1000})
        await self.wire.wait()


async def listening(expected):
    """Waits until the hub's subscription is really there."""
    client = redis.asyncio.Redis.from_url(settings.REDIS_URL)
    async with client:
        for _ in range(100):
            if await client.pubsub_numpat() >= expected:
                return
            await asyncio.sleep(0.02)
    raise AssertionError("the hub never subscribed")


async def open_screen(company_id):
    screen = Screen(tickets.issue(company_id))
    await screen.connect()
    await listening(1)
    return screen


def test_a_screen_hears_about_its_own_company_only():
    async def scenario():
        ours, theirs = await open_screen(1), await open_screen(2)
        event = new_event(Event.Type.RETURNED, 1, {"asset_tag": "CAM-1"}, None, asset_id=7)
        await asyncio.to_thread(announce.announce, [event])
        message = json.loads((await ours.receive())["text"])
        silent = await theirs.wire.receive_nothing()
        await ours.disconnect()
        await theirs.disconnect()
        return message, silent

    message, silent = asyncio.run(scenario())
    assert message["type"] == "checkout.returned"
    assert (message["asset_id"], message["asset_tag"]) == (7, "CAM-1")
    assert silent


@pytest.mark.parametrize("ticket", ["", "made-up", None])
def test_a_ticket_is_needed_and_expires(ticket, monkeypatch):
    if ticket is None:
        ticket = tickets.issue(1)
        monkeypatch.setattr(tickets, "VALID_SECONDS", -1)

    async def scenario():
        screen = Screen(ticket)
        await screen.connect()
        return (await screen.receive())["code"]

    assert asyncio.run(scenario()) == NOT_ALLOWED
    assert not hub.inboxes


def test_a_connection_ends_after_a_while(monkeypatch):
    """The page asks for a new ticket then, and someone who was signed out doesn't get one."""
    monkeypatch.setattr(consumers, "LIFETIME", (0.05, 0.05))

    async def scenario():
        screen = await open_screen(1)
        closed = await screen.receive()
        await screen.disconnect()
        return closed

    assert asyncio.run(scenario()) == {"type": "websocket.close", "code": consumers.COME_BACK}
    assert not hub.inboxes


def test_the_hub_stops_listening_when_the_last_screen_closes():
    async def scenario():
        screen = await open_screen(1)
        await screen.disconnect()
        return hub.listener

    assert asyncio.run(scenario()) is None


def test_a_screen_that_cannot_keep_up_is_told_to_reload():
    async def scenario():
        slow = Hub()
        inbox = asyncio.Queue(BACKLOG)
        slow.inboxes[1].add(inbox)
        for n in range(BACKLOG + 1):
            slow.deliver(1, str(n))
        return [inbox.get_nowait() for _ in range(inbox.qsize())]

    assert asyncio.run(scenario()) == ['{"type": "refresh"}']


@pytest.mark.django_db(transaction=True)
def test_a_change_is_announced_only_after_it_is_saved(monkeypatch):
    announced = []
    monkeypatch.setattr("events.services.announce", announced.extend)
    company = make_company("home")

    with pytest.raises(RuntimeError), transaction.atomic():
        record([new_event(Event.Type.OVERDUE, company.pk, {}, None)])
        raise RuntimeError
    assert announced == []

    member, asset = make_member(), make_asset()
    data = {"asset_tag": asset.asset_tag, "due_at": in_days(1).isoformat()}
    api(member).post("/api/v1/checkouts/", data)
    assert [event.type for event in announced] == ["checkout.created"]
    # Members see these too, so they must not say who it was.
    assert set(announce.summary_of(announced[0])) == {
        "type",
        "asset_id",
        "asset_tag",
        "asset_status",
    }


@pytest.mark.django_db
def test_the_api_gives_out_tickets():
    member = make_member()
    answer = api(member).post("/api/v1/live/ticket/").json()
    assert tickets.company_of(answer["ticket"]) == member.company_id


@pytest.mark.django_db(transaction=True)
def test_check_outs_work_when_live_updates_cannot(monkeypatch):
    monkeypatch.setattr(announce, "client", redis.Redis(port=1, socket_connect_timeout=0.2))
    data = {"asset_tag": make_asset().asset_tag, "due_at": in_days(1).isoformat()}
    assert api(make_member()).post("/api/v1/checkouts/", data).status_code == 201
