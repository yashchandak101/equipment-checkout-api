"""What customers see of the things that they can rent."""

from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
import urllib3
from PIL import Image

from photos import tasks
from photos.models import Photo
from rentals.models import Product, shop_of

from .factories import api, home, make_company, make_manager, make_member, make_owner
from .test_photos import bring_back, files_of, picture, upload
from .test_rentals import make_product

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def shop():
    shop = shop_of(home())
    shop.is_open = True
    shop.save()
    return shop


def show(product, photo_ids, person=None):
    return api(person or make_manager()).patch(
        f"/api/v1/products/{product.pk}/", {"photo_ids": photo_ids}
    )


def photos_in_shop(product):
    answer = api(None).get(f"/api/v1/shops/home/products/{product.slug}/").json()
    return answer["offer"]["photos"]


def test_a_photo_from_the_owner_to_the_customer():
    owner = make_owner()
    product = make_product()
    photo_id = upload(owner, picture(2000, 1000))
    saved = show(product, [photo_id], owner)
    assert saved.status_code == 200, saved.json()
    assert [one["status"] for one in saved.json()["photos"]] == ["WAITING"]
    assert photos_in_shop(product) == [], "nobody sees half a photo"

    tasks.prepare_photo(photo_id)

    [photo] = photos_in_shop(product)
    assert photo["id"] == photo_id
    for size, width in {"small": 320, "medium": 800, "large": 1600}.items():
        leads = api(None).get(photo[f"{size}_url"])
        assert leads.status_code == 302
        assert leads["Cache-Control"] == "public, max-age=1800"
        file = urllib3.request("GET", leads["Location"])
        assert file.headers["Cache-Control"] == "public, max-age=31536000, immutable"
        found = Image.open(BytesIO(file.data))
        assert (found.format, found.size) == ("WEBP", (width, width // 2))
    assert files_of(owner.company_id) == ["large", "medium", "small"]
    # The list has it too, and so have the people at the counter.
    [offer] = api(None).get("/api/v1/shops/home/products/").json()
    assert [one["id"] for one in offer["photos"]] == [photo_id]


def test_the_owner_decides_which_one_comes_first():
    owner = make_owner()
    product = make_product()
    first, second, third = (upload(owner) for _ in range(3))
    show(product, [first, second], owner)
    answer = show(product, [third, first], owner).json()
    assert [one["id"] for one in answer["photos"]] == [third, first]
    left = Photo.objects.get(pk=second)
    assert left.product is None
    # It's erased once nobody wants it back.
    Photo.objects.filter(pk=second).update(created_at=left.created_at - timedelta(days=2))
    tasks.tidy_photos()
    assert not Photo.objects.filter(pk=second).exists()
    assert Photo.objects.filter(product=product).count() == 2


def test_other_changes_leave_the_photos_alone():
    owner = make_owner()
    product = make_product()
    photo_id = upload(owner)
    show(product, [photo_id], owner)
    answer = api(owner).patch(f"/api/v1/products/{product.pk}/", {"name": "Sony FX3 body"})
    assert [one["id"] for one in answer.json()["photos"]] == [photo_id]
    assert show(product, [], owner).json()["photos"] == []


def test_a_new_product_can_have_photos_at_once():
    owner = make_owner()
    make_product()
    photo_id = upload(owner)
    data = {"name": "Ring light", "category": "cameras", "daily_price": 100_00}
    answer = api(owner).post("/api/v1/products/", data | {"photo_ids": [photo_id]})
    assert answer.status_code == 201, answer.json()
    assert [one["id"] for one in answer.json()["photos"]] == [photo_id]


def test_photos_of_something_else_cannot_be_shown():
    """Above all, not the one of a customer's ID."""
    owner = make_owner()
    product = make_product()
    taken = upload(owner)
    bring_back(owner, [taken])
    someone_elses = upload(make_manager())
    for photo_id in (taken, someone_elses, str(uuid4())):
        answer = show(product, [photo_id], owner)
        assert (answer.status_code, answer.json()["code"]) == (400, "photo_not_found")
    tasks.prepare_photo(taken)
    assert api(None).get(f"/api/v1/shop-photos/{taken}/small/").status_code == 404


def test_only_these_sizes_are_there():
    owner = make_owner()
    photo_id = upload(owner)
    show(make_product(), [photo_id], owner)
    waiting = api(None).get(f"/api/v1/shop-photos/{photo_id}/small/")
    tasks.prepare_photo(photo_id)
    original = api(None).get(f"/api/v1/shop-photos/{photo_id}/original/")
    assert (waiting.status_code, original.status_code) == (404, 404)


def test_a_see_through_picture_gets_a_white_background():
    """Manufacturers have photos like that, and shops use them."""
    owner = make_owner()
    file = BytesIO()
    cut_out = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    cut_out.paste((200, 30, 30, 255), (100, 100, 300, 300))
    cut_out.save(file, "PNG")
    photo_id = upload(owner, file.getvalue())
    show(make_product(), [photo_id], owner)
    tasks.prepare_photo(photo_id)
    leads = api(None).get(f"/api/v1/shop-photos/{photo_id}/medium/")
    found = Image.open(BytesIO(urllib3.request("GET", leads["Location"]).data))
    corner, middle = found.getpixel((5, 5)), found.getpixel((200, 200))
    assert min(corner) > 250, corner
    assert middle[0] > 150 > middle[1], middle


def test_members_and_other_companies_cannot_change_photos():
    product = make_product()
    member = make_member()
    assert show(product, [upload(member)], member).status_code == 403
    rival = make_owner(company=make_company("rival"))
    assert show(product, [upload(rival)], rival).status_code == 404
    assert not Product.objects.get(pk=product.pk).photos.exists()
