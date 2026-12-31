"""Members act for themselves. Managers act for anyone."""

import pytest

from core.models import Location

from .factories import (
    api,
    home,
    in_days,
    make_asset,
    make_category,
    make_checkout,
    make_employee,
    make_member,
)

pytestmark = pytest.mark.django_db


def check_out_body(**extra):
    return {"asset_tag": make_asset().asset_tag, "due_at": in_days(2).isoformat()} | extra


def test_nothing_works_without_signing_in():
    client = api(None)
    for path in ("assets/", "checkouts/", "reservations/", "reports/overdue/"):
        response = client.get(f"/api/v1/{path}")
        assert response.status_code == 401
        assert response.json()["code"] == "not_authenticated"


def test_members_cannot_check_out_for_someone_else():
    data = check_out_body(employee_code=make_employee().employee_code)

    response = api(make_member()).post("/api/v1/checkouts/", data)

    assert response.status_code == 403
    assert response.json()["code"] == "not_allowed"


def test_managers_can_check_out_for_someone_else(manager):
    employee = make_employee()

    response = manager.post(
        "/api/v1/checkouts/", check_out_body(employee_code=employee.employee_code)
    )

    assert response.status_code == 201
    assert response.json()["employee_code"] == employee.employee_code


def test_other_peoples_records_look_like_they_do_not_exist(manager):
    owner, other = make_member(), make_member()
    checkout = make_checkout(make_asset(), owner)
    path = f"/api/v1/checkouts/{checkout.pk}/"

    assert api(owner).get(path).status_code == 200
    assert manager.get(path).status_code == 200
    assert api(other).get(path).status_code == 404
    assert api(other).post(f"{path}return/", {}).status_code == 404
    assert api(other).get("/api/v1/checkouts/").json()["results"] == []


def test_members_only_see_their_own_summary(manager):
    owner = make_member()
    path = f"/api/v1/employees/{owner.employee_code}/summary/"

    assert api(owner).get(path).status_code == 200
    assert manager.get(path).status_code == 200

    hidden = api(make_member()).get(path)
    unknown = api(make_member()).get("/api/v1/employees/NO-SUCH/summary/")
    assert hidden.status_code == unknown.status_code == 404
    assert hidden.json() == unknown.json()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/reports/overdue/"),
        ("post", "/api/v1/assets/"),
        ("post", "/api/v1/assets/1/finish-maintenance/"),
    ],
)
def test_manager_only_endpoints_refuse_members(method, path):
    assert getattr(api(make_member()), method)(path).status_code == 403


def test_managers_can_add_and_change_assets(manager):
    make_category(home())
    data = {
        "asset_tag": "NEW",
        "name": "Drone",
        "category": "cameras",
        "purchase_date": "2026-01-05",
    }

    response = manager.post("/api/v1/assets/", data)

    assert response.status_code == 201
    assert response.json()["status"] == "AVAILABLE"

    path = f"/api/v1/assets/{response.json()['id']}/"
    assert manager.patch(path, {"name": "Drone 2"}).json()["name"] == "Drone 2"
    assert manager.patch(path, {"status": "MAINTENANCE"}).json()["status"] == "AVAILABLE"
    again = manager.post("/api/v1/assets/", data)
    assert again.json()["code"] == "asset_tag_taken"


def test_a_category_that_does_not_exist_is_refused(manager):
    data = {"asset_tag": "NEW", "name": "Drone", "category": "boats", "purchase_date": "2026-01-05"}
    assert set(manager.post("/api/v1/assets/", data).json()["errors"]) == {"category"}


@pytest.mark.parametrize("kind", ["categories", "locations"])
def test_two_categories_or_places_cannot_have_the_same_name(manager, kind):
    path = f"/api/v1/{kind}/"
    assert manager.post(path, {"name": "Shelf"}).status_code == 201
    other = manager.post(path, {"name": "Drawer"}).json()
    for answer in (
        manager.post(path, {"name": "Shelf"}),
        manager.patch(f"{path}{other['id']}/", {"name": "Shelf"}),
    ):
        assert (answer.status_code, answer.json()["code"]) == (409, "name_taken")


@pytest.mark.parametrize("kind", ["categories", "locations"])
def test_a_category_or_place_can_only_be_removed_once_nothing_uses_it(manager, kind):
    place = Location.objects.create(company=home(), name="Warehouse")
    asset = make_asset(location=place)
    record = {"categories": asset.category, "locations": place}[kind]
    url = f"/api/v1/{kind}/{record.pk}/"

    refused = manager.delete(url)
    asset.delete()

    assert (refused.status_code, refused.json()["code"]) == (409, "still_in_use")
    assert manager.delete(url).status_code == 204
