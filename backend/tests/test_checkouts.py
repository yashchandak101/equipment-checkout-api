from datetime import timedelta

import pytest
from django.utils import timezone

from core.models import Asset, CheckOut

from .factories import (
    ITEMS_PER_PERSON,
    api,
    in_days,
    make_asset,
    make_checkout,
    make_company,
    make_employee,
    make_member,
    make_owner,
)

pytestmark = pytest.mark.django_db

URL = "/api/v1/checkouts/"


def body(asset, employee=None, days=5):
    data = {"asset_tag": asset.asset_tag, "due_at": in_days(days).isoformat()}
    return data | ({"employee_code": employee.employee_code} if employee else {})


class TestCheckOut:
    def test_marks_the_asset_as_taken(self):
        asset, member = make_asset(), make_member()

        response = api(member).post(URL, body(asset))

        assert response.status_code == 201
        assert response.json()["employee_code"] == member.employee_code
        asset.refresh_from_db()
        assert asset.status == Asset.Status.CHECKED_OUT

    @pytest.mark.parametrize("status", [Asset.Status.CHECKED_OUT, Asset.Status.MAINTENANCE])
    def test_refuses_an_asset_that_is_not_available(self, status):
        response = api(make_member()).post(URL, body(make_asset(status=status)))

        assert response.status_code == 409
        assert response.json()["code"] == "asset_unavailable"

    def test_refuses_more_than_the_limit(self):
        member = make_member()
        for _ in range(ITEMS_PER_PERSON):
            assert api(member).post(URL, body(make_asset())).status_code == 201

        response = api(member).post(URL, body(make_asset()))

        assert response.status_code == 409
        assert response.json()["code"] == "checkout_limit_reached"

    def test_owners_set_the_limits(self):
        owner, member = api(make_owner()), api(make_member())
        rules = {"items_per_person": 1, "longest_loan_days": 3}
        assert member.patch("/api/v1/company/", rules).status_code == 403
        assert owner.patch("/api/v1/company/", rules).status_code == 200

        too_long = member.post(URL, body(make_asset(), days=4)).json()
        assert member.post(URL, body(make_asset(), days=2)).status_code == 201
        too_many = member.post(URL, body(make_asset(), days=2)).json()

        assert (too_long["code"], too_many["code"]) == ("invalid_period", "checkout_limit_reached")
        for wrong in [{"items_per_person": 0}, {"longest_loan_days": 366}]:
            assert owner.patch("/api/v1/company/", wrong).status_code == 400

    @pytest.mark.parametrize("days", [-1, 31])
    def test_refuses_a_due_date_in_the_past_or_too_far_ahead(self, days):
        response = api(make_member()).post(URL, body(make_asset(), days=days))

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_period"

    def test_refuses_an_inactive_employee(self, manager):
        response = manager.post(URL, body(make_asset(), make_employee(is_active=False)))

        assert response.status_code == 400
        assert response.json()["code"] == "employee_inactive"

    def test_unknown_asset_or_employee(self, manager):
        asset, employee = make_asset(), make_employee()

        assert manager.post(URL, body(asset, employee) | {"asset_tag": "NO"}).status_code == 404
        assert manager.post(URL, body(asset, employee) | {"employee_code": "NO"}).status_code == 404

    def test_a_refused_check_out_changes_nothing(self):
        member = make_member()
        for _ in range(ITEMS_PER_PERSON):
            make_checkout(make_asset(), member)
        asset = make_asset()

        api(member).post(URL, body(asset))

        asset.refresh_from_db()
        assert asset.status == Asset.Status.AVAILABLE
        assert CheckOut.objects.filter(asset=asset).count() == 0


class TestReturn:
    def test_makes_the_asset_available_again(self):
        asset, member = make_asset(), make_member()
        checkout = make_checkout(asset, member)

        response = api(member).post(f"{URL}{checkout.pk}/return/", {"condition_note": "All good"})

        assert response.status_code == 200
        assert response.json()["condition_note"] == "All good"
        assert response.json()["returned_at"] is not None
        asset.refresh_from_db()
        assert asset.status == Asset.Status.AVAILABLE

    def test_can_send_the_asset_to_maintenance_and_back(self, manager):
        asset, member = make_asset(), make_member()
        checkout = make_checkout(asset, member)

        api(member).post(f"{URL}{checkout.pk}/return/", {"needs_maintenance": True})
        asset.refresh_from_db()
        assert asset.status == Asset.Status.MAINTENANCE

        url = f"/api/v1/assets/{asset.pk}/finish-maintenance/"
        assert manager.post(url).json()["status"] == Asset.Status.AVAILABLE
        assert manager.post(url).json()["code"] == "not_in_maintenance"

    def test_refuses_a_second_return(self):
        member = make_member()
        checkout = make_checkout(make_asset(), member)

        api(member).post(f"{URL}{checkout.pk}/return/", {})
        response = api(member).post(f"{URL}{checkout.pk}/return/", {})

        assert response.status_code == 409
        assert response.json()["code"] == "already_returned"


class TestList:
    def test_pages_through_everything_newest_first_without_repeats(self, manager):
        employee = make_employee()
        # Two rows share each time, to prove that ties don't get lost between pages.
        times = [in_days(-20 + n // 2) for n in range(10)]
        for time in times:
            make_checkout(
                make_asset(),
                employee,
                checked_out_at=time,
                due_at=in_days(1),
                returned_at=in_days(0),
            )

        seen, url = [], f"{URL}?page_size=3"
        while url:
            page = manager.get(url).json()
            seen += [row["id"] for row in page["results"]]
            url = page["next"]

        newest_first = CheckOut.objects.order_by("-checked_out_at", "-id")
        assert seen == list(newest_first.values_list("id", flat=True))

    def test_filters(self, manager):
        employee = make_employee()
        still_out = make_checkout(make_asset(), employee)
        returned = make_checkout(make_asset(), make_employee(), returned_at=in_days(0))

        def ids(query):
            return [row["id"] for row in manager.get(f"{URL}?{query}").json()["results"]]

        assert ids("open=true") == [still_out.pk]
        assert ids("open=false") == [returned.pk]
        assert ids(f"employee_code={employee.employee_code}") == [still_out.pk]
        assert ids(f"asset_tag={returned.asset.asset_tag}") == [returned.pk]


def test_asset_page_shows_who_has_it():
    asset, holder = make_asset(), make_member()
    viewer = api(make_member())
    assert viewer.get(f"/api/v1/assets/{asset.pk}/").json()["current_holder"] is None

    make_checkout(asset, holder)

    shown = viewer.get(f"/api/v1/assets/{asset.pk}/").json()["current_holder"]
    assert shown["employee_code"] == holder.employee_code


def test_late_check_outs_can_be_listed_on_their_own(manager):
    late = make_checkout(
        make_asset(), make_employee(), checked_out_at=in_days(-9), due_at=in_days(-1)
    )
    on_time = make_checkout(make_asset(), make_employee())

    def listed(late: str) -> list[int]:
        return [row["id"] for row in manager.get(URL, {"late": late}).json()["results"]]

    assert listed("true") == [late.pk]
    assert listed("false") == [on_time.pk]


class TestAfterBeingOffline:
    """A phone without internet keeps what people do, and tells us later."""

    def take(self, member, asset, hours_ago, due_in_days=1):
        happened_at = timezone.now() - timedelta(hours=hours_ago)
        data = body(asset, days=due_in_days) | {"happened_at": happened_at.isoformat()}
        return api(member).post(URL, data), happened_at

    def test_things_keep_the_time_they_really_happened(self):
        member, asset = make_member(), make_asset()

        answer, taken_at = self.take(member, asset, hours_ago=5)
        returned_at = timezone.now() - timedelta(hours=1)
        path = f"{URL}{answer.json()['id']}/return/"
        api(member).post(path, {"happened_at": returned_at.isoformat()})

        checkout = CheckOut.objects.get()
        assert (checkout.checked_out_at, checkout.returned_at) == (taken_at, returned_at)

    def test_something_already_due_back_is_late_and_not_refused(self):
        answer, _ = self.take(make_member(), make_asset(), hours_ago=5, due_in_days=-0.1)
        assert answer.status_code == 201

    def test_a_fast_clock_counts_as_now(self):
        answer, _ = self.take(make_member(), make_asset(), hours_ago=-2)
        assert answer.status_code == 201
        assert CheckOut.objects.get().checked_out_at <= timezone.now()

    def test_nothing_is_added_from_too_long_ago(self):
        answer, _ = self.take(make_member(), make_asset(), hours_ago=73)
        assert answer.json()["code"] == "too_long_ago"

    def test_two_people_cannot_have_had_the_same_item(self):
        asset = make_asset()
        make_checkout(asset, make_member(), returned_at=timezone.now() - timedelta(hours=2))
        Asset.objects.update(status=Asset.Status.AVAILABLE)

        overlapping, _ = self.take(make_member(), asset, hours_ago=3)
        afterwards, _ = self.take(make_member(), asset, hours_ago=1)

        assert overlapping.json()["code"] == "asset_unavailable"
        assert afterwards.status_code == 201

    def test_a_slow_clock_does_not_make_two_people_overlap(self):
        asset = make_asset()
        returned_at = timezone.now() - timedelta(hours=1)
        make_checkout(asset, make_member(), returned_at=returned_at)
        Asset.objects.update(status=Asset.Status.AVAILABLE)

        moment = returned_at - timedelta(seconds=40)
        data = body(asset) | {"happened_at": moment.isoformat()}
        answer = api(make_member()).post(URL, data)

        assert answer.status_code == 201
        assert CheckOut.objects.get(returned_at=None).checked_out_at == returned_at

    def test_a_return_is_never_before_the_check_out(self):
        member = make_member()
        checkout = make_checkout(make_asset(), member)
        earlier = checkout.checked_out_at - timedelta(hours=1)

        api(member).post(f"{URL}{checkout.pk}/return/", {"happened_at": earlier.isoformat()})

        checkout.refresh_from_db()
        assert checkout.returned_at == checkout.checked_out_at


def test_a_label_leads_to_its_item():
    member, asset = make_member(), make_asset()
    url = f"/api/v1/assets/by-label/{asset.label_code}/"

    assert api(member).get(url.lower()).json()["asset_tag"] == asset.asset_tag
    assert api(make_member(company=make_company("other"))).get(url).status_code == 404
    [item] = api(member).get("/api/v1/board/").json()["items"]
    assert item["label_code"] == asset.label_code
