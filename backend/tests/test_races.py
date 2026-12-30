"""Many requests at the same instant, each on its own database connection.

These only mean something on a real PostgreSQL. They commit for real, so each
test starts with empty tables instead of rolling back.
"""

import random
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import IntegrityError, connections

from common.errors import DomainError
from companies.tenancy import for_all_companies
from core import services
from core.models import Asset, CheckOut, Reservation

from .factories import (
    ITEMS_PER_PERSON,
    api,
    home,
    in_days,
    make_asset,
    make_checkout,
    make_employee,
    make_member,
)

pytestmark = pytest.mark.django_db(transaction=True)


def all_at_once(calls):
    """Runs every call in its own thread, released together. Returns the results in order."""
    start = threading.Barrier(len(calls))

    def run(call):
        try:
            start.wait(timeout=10)
            with for_all_companies():
                return call()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def post(member, path, data):
    return lambda: api(member).post(f"/api/v1/{path}", data)


def outcomes(responses):
    return Counter(r.json().get("code", r.status_code) for r in responses)


def test_twenty_people_want_the_same_asset():
    asset = make_asset()
    data = {"asset_tag": asset.asset_tag, "due_at": in_days(2).isoformat()}

    responses = all_at_once([post(make_member(), "checkouts/", data) for _ in range(20)])

    assert outcomes(responses) == {201: 1, "asset_unavailable": 19}
    assert CheckOut.objects.filter(asset=asset, returned_at=None).count() == 1


def test_one_person_asks_for_ten_assets():
    member = make_member()
    calls = [
        post(
            member,
            "checkouts/",
            {"asset_tag": make_asset().asset_tag, "due_at": in_days(2).isoformat()},
        )
        for _ in range(10)
    ]

    responses = all_at_once(calls)

    assert outcomes(responses) == {201: 3, "checkout_limit_reached": 7}


def test_ten_people_book_overlapping_periods():
    asset = make_asset()
    calls = [
        post(
            make_member(),
            "reservations/",
            {
                "asset_tag": asset.asset_tag,
                "starts_at": in_days(2 + n / 10).isoformat(),
                "ends_at": in_days(5).isoformat(),
            },
        )
        for n in range(10)
    ]

    assert outcomes(all_at_once(calls)) == {201: 1, "reservation_clash": 9}


def test_the_same_check_out_is_returned_ten_times():
    member = make_member()
    checkout = make_checkout(make_asset(), member)

    responses = all_at_once([post(member, f"checkouts/{checkout.pk}/return/", {})] * 10)

    assert outcomes(responses) == {200: 1, "already_returned": 9}


def test_checking_out_against_booking_the_same_period():
    # The two rules live in different tables, so only the lock on the asset
    # keeps them apart. Repeat it, because either request may win.
    for _ in range(10):
        asset = make_asset()
        until = in_days(4).isoformat()
        responses = all_at_once(
            [
                post(make_member(), "checkouts/", {"asset_tag": asset.asset_tag, "due_at": until}),
                post(
                    make_member(),
                    "reservations/",
                    {
                        "asset_tag": asset.asset_tag,
                        "starts_at": in_days(1).isoformat(),
                        "ends_at": until,
                    },
                ),
            ]
        )
        assert sorted(r.status_code for r in responses) == [201, 409]


def test_the_database_refuses_what_the_code_should_never_try():
    asset = make_asset()
    make_checkout(asset, make_employee())
    with pytest.raises(IntegrityError, match="one_open_checkout_per_asset"):
        make_checkout(asset, make_employee())

    booking = {"company": home(), "asset": asset, "starts_at": in_days(1), "ends_at": in_days(3)}
    Reservation.objects.create(employee=make_employee(), **booking)
    with pytest.raises(IntegrityError, match="no_overlapping_reservations"):
        Reservation.objects.create(employee=make_employee(), **booking)


def test_a_storm_of_random_actions_leaves_consistent_data():
    assets = [make_asset() for _ in range(4)]
    employees = [make_employee() for _ in range(3)]
    company_id = home().pk

    def busy_person(seed):
        rng = random.Random(seed)  # noqa: S311
        for _ in range(40):
            asset, employee = rng.choice(assets), rng.choice(employees)
            who = {"asset_tag": asset.asset_tag, "employee_code": employee.employee_code}
            start = in_days(rng.uniform(0.1, 20))
            try:
                match rng.randrange(4):
                    case 0:
                        services.check_out(company_id, **who, due_at=in_days(rng.uniform(1, 20)))
                    case 1:
                        still_out = CheckOut.objects.filter(asset=asset, returned_at=None).first()
                        if still_out:
                            services.return_checkout(still_out.pk)
                    case 2:
                        services.reserve(
                            company_id,
                            **who,
                            starts_at=start,
                            ends_at=start + (start - in_days(0)),
                        )
                    case 3:
                        booking = Reservation.objects.active().filter(asset=asset).first()
                        if booking:
                            services.cancel_reservation(booking.pk)
            except DomainError:
                pass  # Being refused is fine. A deadlock or a broken rule isn't.

    all_at_once([lambda seed=seed: busy_person(seed) for seed in range(8)])

    assert CheckOut.objects.count() > 0
    for asset in assets:
        asset.refresh_from_db()
        still_out = CheckOut.objects.filter(asset=asset, returned_at=None).count()
        assert still_out == (1 if asset.status == Asset.Status.CHECKED_OUT else 0)
    for employee in employees:
        still_out = CheckOut.objects.filter(employee=employee, returned_at=None).count()
        assert still_out <= ITEMS_PER_PERSON
