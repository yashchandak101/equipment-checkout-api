from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from core.models import Asset, Reservation
from core.services import MAX_ACTIVE_RESERVATIONS, PICKUP_WINDOW, release_uncollected_reservations

from .factories import api, home, in_days, make_asset, make_checkout, make_member

pytestmark = pytest.mark.django_db

URL = "/api/v1/reservations/"


def body(asset, start, end):
    return {
        "asset_tag": asset.asset_tag,
        "starts_at": in_days(start).isoformat(),
        "ends_at": in_days(end).isoformat(),
    }


def book(member, asset, start, end):
    return api(member).post(URL, body(asset, start, end))


class TestBooking:
    def test_books_a_future_period(self):
        member = make_member()

        response = book(member, make_asset(), 1, 3)

        assert response.status_code == 201
        assert response.json()["status"] == "ACTIVE"
        assert response.json()["employee_code"] == member.employee_code

    @pytest.mark.parametrize(
        ("start", "end"), [(1, 3), (4, 6), (3, 4), (0.5, 8)], ids=["before", "after", "in", "all"]
    )
    def test_refuses_any_overlap(self, start, end):
        asset = make_asset()
        book(make_member(), asset, 2, 5)

        response = book(make_member(), asset, start, end)

        assert response.status_code == 409
        assert response.json()["code"] == "reservation_clash"

    def test_one_booking_can_start_when_another_ends(self):
        asset = make_asset()
        handover = in_days(3).isoformat()

        first = api(make_member()).post(URL, body(asset, 1, 3) | {"ends_at": handover})
        second = api(make_member()).post(URL, body(asset, 3, 5) | {"starts_at": handover})

        assert (first.status_code, second.status_code) == (201, 201)

    def test_a_cancelled_booking_frees_the_period(self):
        asset, member = make_asset(), make_member()
        booking = book(member, asset, 1, 3).json()

        cancelled = api(member).post(f"{URL}{booking['id']}/cancel/")

        assert cancelled.json()["status"] == "CANCELLED"
        assert book(make_member(), asset, 1, 3).status_code == 201
        again = api(member).post(f"{URL}{booking['id']}/cancel/")
        assert again.json()["code"] == "reservation_closed"

    def test_refuses_a_period_when_the_asset_is_still_out(self):
        asset = make_asset()
        make_checkout(asset, make_member(), due_at=in_days(4))

        assert book(make_member(), asset, 3, 6).json()["code"] == "reservation_clash"
        assert book(make_member(), asset, 5, 6).status_code == 201

    @pytest.mark.parametrize(
        ("start", "end"), [(-1, 1), (91, 92), (2, 1), (1, 32)], ids=["past", "far", "back", "long"]
    )
    def test_refuses_an_impossible_period(self, start, end):
        response = book(make_member(), make_asset(), start, end)

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_period"

    def test_refuses_too_many_active_bookings(self):
        member = make_member()
        for _ in range(MAX_ACTIVE_RESERVATIONS):
            assert book(member, make_asset(), 1, 2).status_code == 201

        response = book(member, make_asset(), 1, 2)

        assert response.json()["code"] == "reservation_limit_reached"


class TestCheckingOutABookedAsset:
    def check_out(self, member, asset, days):
        data = {"asset_tag": asset.asset_tag, "due_at": in_days(days).isoformat()}
        return api(member).post("/api/v1/checkouts/", data)

    def test_others_must_bring_it_back_before_the_booking(self):
        asset = make_asset()
        book(make_member(), asset, 3, 5)
        other = make_member()

        too_long = self.check_out(other, asset, 4)

        assert too_long.json()["code"] == "asset_reserved"
        assert self.check_out(other, asset, 2).status_code == 201

    def test_the_refusal_says_when_on_the_companys_clock(self):
        asset, starts_at = make_asset(), in_days(3).replace(hour=8, minute=30)
        period = {"starts_at": starts_at, "ends_at": starts_at + timedelta(days=1)}
        Reservation.objects.create(
            company_id=asset.company_id, asset=asset, employee=make_member(), **period
        )

        answer = self.check_out(make_member(), asset, 5).json()

        in_kolkata = starts_at.astimezone(ZoneInfo("Asia/Kolkata"))
        assert answer["detail"].endswith(f"{in_kolkata.day} {in_kolkata:%b}, 2:00 PM.")

    def test_the_person_who_booked_it_collects_it(self):
        asset, member = make_asset(), make_member()
        booking = book(member, asset, 0.01, 3).json()

        checkout = self.check_out(member, asset, 3).json()

        reservation = Reservation.objects.get(pk=booking["id"])
        assert reservation.status == Reservation.Status.FULFILLED
        assert reservation.checkout_id == checkout["id"]


def test_uncollected_bookings_are_released():
    asset, member = make_asset(), make_member()
    now = in_days(0)
    missed = Reservation.objects.create(
        company=home(),
        asset=asset,
        employee=member,
        starts_at=now - PICKUP_WINDOW - timedelta(minutes=1),
        ends_at=in_days(2),
    )
    recent = Reservation.objects.create(
        company=home(),
        asset=make_asset(),
        employee=member,
        starts_at=in_days(-0.5),
        ends_at=in_days(2),
    )

    assert release_uncollected_reservations() == 1
    assert release_uncollected_reservations() == 0

    missed.refresh_from_db()
    recent.refresh_from_db()
    assert missed.status == Reservation.Status.EXPIRED
    assert recent.status == Reservation.Status.ACTIVE


def test_schedule_shows_when_an_asset_is_taken_but_not_by_whom():
    asset = make_asset(status=Asset.Status.AVAILABLE)
    make_checkout(asset, make_member(), due_at=in_days(2))
    book(make_member(), asset, 3, 5)

    periods = api(make_member()).get(f"/api/v1/assets/{asset.pk}/schedule/").json()

    assert [p["kind"] for p in periods] == ["checked_out", "reserved"]
    assert set(periods[0]) == {"kind", "starts_at", "ends_at"}
