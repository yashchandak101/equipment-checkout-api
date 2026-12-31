import uuid

import pytest
from django.utils import timezone

from common.models import IdempotencyRecord
from common.tasks import KEEP_ANSWERS_FOR, clean_up
from core.models import CheckOut
from core.services import OFFLINE_FOR

from .factories import api, in_days, make_asset, make_checkout, make_employee, make_member
from .test_races import all_at_once

pytestmark = pytest.mark.django_db

URL = "/api/v1/checkouts/"


def body(asset):
    return {"asset_tag": asset.asset_tag, "due_at": in_days(2).isoformat()}


def send(member, data, key):
    return api(member).post(URL, data, headers={"Idempotency-Key": key})


def test_a_retry_gets_the_first_answer_and_changes_nothing():
    member, data, key = make_member(), body(make_asset()), str(uuid.uuid4())

    first, retry = send(member, data, key), send(member, data, key)

    assert first.status_code == retry.status_code == 201
    assert first.content == retry.content
    assert "Idempotent-Replayed" not in first.headers
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert CheckOut.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_ten_copies_at_once_create_one_check_out():
    member, data, key = make_member(), body(make_asset()), str(uuid.uuid4())

    responses = all_at_once([lambda: send(member, data, key)] * 10)

    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert CheckOut.objects.count() == 1


def test_a_key_cannot_be_used_for_a_different_request():
    member, key = make_member(), str(uuid.uuid4())
    send(member, body(make_asset()), key)

    response = send(member, body(make_asset()), key)

    assert response.status_code == 422
    assert response.json()["code"] == "idempotency_key_reused"
    assert CheckOut.objects.count() == 1


def test_a_refused_request_can_be_tried_again_with_the_same_key(manager):
    asset, member, key = make_asset(), make_member(), str(uuid.uuid4())
    blocker = make_checkout(asset, make_employee())
    data = body(asset)

    assert send(member, data, key).json()["code"] == "asset_unavailable"
    manager.post(f"{URL}{blocker.pk}/return/", {})

    assert send(member, data, key).status_code == 201


def test_two_people_can_use_the_same_key():
    key = "0001"
    assert send(make_member(), body(make_asset()), key).status_code == 201
    assert send(make_member(), body(make_asset()), key).status_code == 201


def test_refuses_a_key_that_is_too_long():
    response = send(make_member(), body(make_asset()), "x" * 256)
    assert response.json()["code"] == "invalid_idempotency_key"


def test_answers_are_kept_for_longer_than_a_phone_can_be_offline():
    assert KEEP_ANSWERS_FOR > OFFLINE_FOR


def test_old_answers_are_deleted():
    member = make_member()
    for key in ("old", "new"):
        send(member, body(make_asset()), key)
    IdempotencyRecord.objects.filter(key="old").update(created_at=timezone.now() - KEEP_ANSWERS_FOR)

    clean_up()

    assert list(IdempotencyRecord.objects.values_list("key", flat=True)) == ["new"]
