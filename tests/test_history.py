import pytest
from django.db import IntegrityError, transaction

from core.models import CheckOut
from core.services import flag_overdue
from events.models import Event
from events.services import new_event, record

from .factories import api, in_days, make_asset, make_checkout, make_employee, make_member

pytestmark = pytest.mark.django_db


def test_every_step_is_recorded_with_who_did_it(manager):
    asset, member = make_asset(), make_member()
    checkout = api(member).post(
        "/api/v1/checkouts/",
        {"asset_tag": asset.asset_tag, "due_at": in_days(2).isoformat()},
        headers={"X-Request-ID": "front-desk-1234"},
    )
    path = f"/api/v1/checkouts/{checkout.json()['id']}/return/"
    api(member).post(path, {"needs_maintenance": True, "condition_note": "Cracked lens"})
    manager.post(f"/api/v1/assets/{asset.pk}/finish-maintenance/")

    history = manager.get(f"/api/v1/assets/{asset.pk}/history/").json()["results"]

    assert [event["type"] for event in reversed(history)] == [
        "checkout.created",
        "checkout.returned",
        "asset.maintenance_finished",
    ]
    assert history[-1]["actor"] == member.user.username
    assert history[-1]["request_id"] == "front-desk-1234"
    assert history[1]["data"]["condition_note"] == "Cracked lens"
    assert history[1]["data"]["asset_status"] == "MAINTENANCE"


def test_members_cannot_read_the_history():
    path = f"/api/v1/assets/{make_asset().pk}/history/"
    assert api(make_member()).get(path).status_code == 403


def test_overdue_check_outs_are_recorded_once():
    late = make_checkout(
        make_asset(), make_employee(), checked_out_at=in_days(-9), due_at=in_days(-2)
    )
    flag_overdue()
    flag_overdue()

    event = Event.objects.get()
    assert event.type == Event.Type.OVERDUE
    assert event.data["checkout_id"] == late.pk
    assert event.actor is None


def test_the_database_refuses_to_change_history():
    record([new_event(Event.Type.RETURNED, make_asset().pk, {}, None)])

    with pytest.raises(IntegrityError, match="append-only"), transaction.atomic():
        Event.objects.update(type=Event.Type.OVERDUE)
    with pytest.raises(IntegrityError, match="append-only"), transaction.atomic():
        Event.objects.all().delete()


@pytest.mark.django_db(transaction=True)
def test_an_event_is_never_saved_without_its_check_out(monkeypatch):
    member, asset = make_member(), make_asset()

    def crash(events):
        record(events)
        raise RuntimeError("the process died before committing")

    monkeypatch.setattr("core.services.record", crash)
    with pytest.raises(RuntimeError, match="died"):
        api(member).post(
            "/api/v1/checkouts/", {"asset_tag": asset.asset_tag, "due_at": in_days(2).isoformat()}
        )

    assert CheckOut.objects.count() == Event.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_recording_outside_a_transaction_is_refused():
    with pytest.raises(RuntimeError, match="transaction"):
        record([new_event(Event.Type.RETURNED, make_asset().pk, {}, None)])
