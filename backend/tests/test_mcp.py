"""Kitroom for other AI programs: a real server, and the official client."""

import asyncio
import threading
import time

import httpx2
import pytest
import urllib3
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from assistant import mcp_server
from companies.models import ApiKey
from config.asgi import application
from core.models import CheckOut, Reservation
from events.models import Event

from .factories import home, in_days, make_asset, make_company, make_manager, make_member

# The server answers in other threads, and those only see what's committed.
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(scope="module")
def address():
    server = uvicorn.Server(uvicorn.Config(application, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture
def camera():
    return make_asset(asset_tag="CAM-001", name="Sony FX3")


def key_of(person, *permissions):
    return ApiKey.generate(
        company=person.company, created_by=person, name="Claude", permissions=list(permissions)
    )[1]


def connected(address, key, work, mode="auto"):
    """Does something with a client that's connected, and gives back what came out."""

    async def scenario():
        headers = {"Authorization": f"Bearer {key}"}
        async with httpx2.AsyncClient(headers=headers) as http:
            wire = streamable_http_client(f"{address}/mcp", http_client=http)
            async with Client(wire, mode=mode) as client:
                return await work(client)

    return asyncio.run(scenario())


def use(address, key, name, **arguments):
    return connected(address, key, lambda client: client.call_tool(name, arguments))


def test_a_program_finds_something_and_books_it(address, camera):
    manager = make_manager()
    key = key_of(manager)
    found = use(address, key, "find_items", words="fx3")
    assert not found.is_error
    [item] = found.structured_content["items"]
    assert (item["tag"], item["status"]) == ("CAM-001", "free")

    start, end = in_days(2).isoformat(), in_days(3).isoformat()
    booked = use(address, key, "book_item", tag="CAM-001", start=start, end=end)
    assert booked.content[0].text.startswith("Booked Sony FX3 (CAM-001)")
    assert Reservation.objects.get().employee == manager
    # It's in the history of the item, like everything that people do.
    assert Event.objects.get(type="reservation.created").actor == manager


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_old_and_new_programs_can_connect(address, mode):
    tools = connected(address, key_of(make_member()), lambda client: client.list_tools(), mode)
    hints = {tool.name: tool.annotations.read_only_hint for tool in tools.tools}
    assert hints["find_items"] is True
    assert hints["check_out_item"] is False


def test_a_key_can_do_what_it_may_and_nothing_else(address, camera):
    manager = make_manager()
    names = {
        permissions: {
            tool.name
            for tool in connected(
                address, key_of(manager, *permissions), lambda client: client.list_tools()
            ).tools
        }
        for permissions in [(), ("view_reports",)]
    }
    assert names[("view_reports",)] - names[()] == {"usage_report"}

    refused = use(address, key_of(manager), "usage_report", days=90)
    assert refused.is_error
    other = make_member(full_name="Zoya Khan")
    until = in_days(1).isoformat()
    refused = use(
        address, key_of(manager), "check_out_item", tag="CAM-001", until=until, person="Zoya"
    )
    assert "Only managers" in refused.content[0].text
    key = key_of(manager, "act_for_others")
    use(address, key, "check_out_item", tag="CAM-001", until=until, person="Zoya")
    assert CheckOut.objects.get().employee == other


def test_a_mistake_is_explained(address):
    key = key_of(make_member())
    wrong = use(address, key, "look_at_item", tag="CAM-9")
    assert wrong.is_error
    assert "no item with the tag" in wrong.content[0].text
    assert "tag: Field required" in use(address, key, "look_at_item").content[0].text


def test_another_company_does_not_exist(address):
    make_asset(asset_tag="SECRET-1", name="Secret drone", company=make_company("rival"))
    key = key_of(make_member())
    assert use(address, key, "find_items", words="secret").structured_content["items"] == []


@pytest.mark.parametrize("kind", ["none", "made up", "revoked", "left"])
def test_nothing_works_without_a_good_key(address, kind):
    person = make_member()
    key = key_of(person)
    if kind == "revoked":
        ApiKey.objects.update(revoked_at=in_days(0))
    if kind == "left":
        person.is_active = False
        person.save()
    headers = {"Accept": "application/json, text/event-stream"}
    if kind != "none":
        headers["Authorization"] = f"Bearer {'kr_wrong' if kind == 'made up' else key}"
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    answer = urllib3.request("POST", f"{address}/mcp", json=body, headers=headers)
    assert answer.status == 401
    assert "Bearer" in answer.headers["WWW-Authenticate"]


def test_a_program_that_runs_wild_has_to_wait(address, monkeypatch):
    monkeypatch.setattr(mcp_server, "PER_MINUTE", 2)
    key = key_of(make_member())

    async def three_times(client):
        return [await client.call_tool("list_bookings", {}) for _ in range(3)]

    answers = connected(address, key, three_times)
    # A new minute may have begun in between.
    assert [answer.is_error for answer in answers] in ([False, False, True], [False] * 3)


def test_the_live_server_still_does_its_other_work(address):
    assert home()
    headers = {"Host": "testserver"}
    health = urllib3.request("GET", f"{address}/api/v1/health/live/", headers=headers)
    assert health.status == 200
