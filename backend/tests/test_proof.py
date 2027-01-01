"""Who took what: signed agreements, IDs, and the parts that belong to an item."""

from datetime import timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
import urllib3
from django.db import IntegrityError, connection, transaction
from PIL import Image

from companies.demo import create_demo_company
from companies.erase import erase_company
from core.models import Asset, CheckOut
from events.models import Event
from photos.models import Photo
from photos.tasks import prepare_photo, tidy_photos
from rentals import agreements
from rentals.models import Agreement, Customer, Rental
from rentals.tasks import forget_old_ids

from .factories import api, in_days, make_manager, make_member
from .test_counter import at_counter, made, shop  # noqa: F401  (the fixture opens the shop)
from .test_photos import files_of, picture, upload
from .test_rentals import (
    bring_back,
    day,
    hand_over,
    link,
    make_product,
    manage,
    paid_rental,
    tags_of,
)

pytestmark = pytest.mark.django_db

PEN = [[n for x in range(100, 900, 50) for n in (x, 150 + x % 70)]]
PARTS = ["Battery", "Charger", "Body cap"]


@pytest.fixture
def signs(shop):  # noqa: F811
    shop.needs_signature = True
    shop.terms = "Nobody else uses the items."
    shop.save()
    return shop


@pytest.fixture
def checks_ids(shop):  # noqa: F811
    shop.needs_id = True
    shop.save()
    return shop


@pytest.fixture
def camera():
    return make_product(parts=PARTS, worth=340_000_00)


def rented(product, **options):
    return made(product, payment={"amount": 7360_00, "provider": "cash"}, **options)


def read(rental, tags=None, without=None):
    """What's on the screen at the counter."""
    body = {"asset_tags": tags or tags_of(rental), "without": without or {}}
    return manage(rental, "agreement", body).json()


def signature(shown, **other):
    return {"name": "Ravi Patidar", "strokes": PEN, "fingerprint": shown["fingerprint"]} | other


def hand_over_signed(rental, tags=None, without=None):
    body = {"asset_tags": tags or tags_of(rental), "without": without or {}}
    return manage(rental, "hand-over", body | {"signature": signature(read(rental, tags, without))})


@pytest.mark.usefixtures("signs")
class TestTheAgreement:
    def test_says_everything_that_matters(self, camera):
        Asset.objects.filter(product=camera).update(serial_number="SN-4471")
        rental = rented(camera)

        content = read(rental)["content"]

        [item] = content["items"]
        assert item == {
            "tag": tags_of(rental)[0],
            "name": "Sony FX3",
            "serial_number": "SN-4471",
            "parts": PARTS,
            "worth": 340_000_00,
        }
        assert content["customer"]["name"] == "Ravi Patidar"
        assert (content["first_day"], content["last_day"]) == (day(0), day(1))
        assert (content["total"], content["deposit"]) == (7360_00, 5000_00)
        last = rental.last_day
        assert f"by 11:59 pm on {last:%A, %-d %B %Y}" in content["promise"]
        assert "Every day after that costs ₹1,000 plus GST." in content["promise"]
        assert content["terms"] == "Nobody else uses the items."
        assert not Agreement.objects.exists(), "reading it saves nothing"

    def test_nobody_gets_anything_without_signing(self, camera):
        rental = rented(camera)
        assert hand_over(rental).json()["code"] == "signature_needed"
        assert not CheckOut.objects.exists()

        handed = hand_over_signed(rental).json()

        assert handed["status"] == "OUT"
        [signed] = handed["agreements"]
        assert signed["signed_by"] == "Ravi Patidar"
        assert signed["witness"].startswith("Test Employee")
        assert Event.objects.filter(type="rental.signed").count() == 1

    def test_a_signature_is_only_good_for_what_they_read(self, camera, signs):
        rental = rented(camera)
        shown = read(rental)
        signs.terms = "And you wash our car."
        signs.save()

        body = {"asset_tags": tags_of(rental), "signature": signature(shown)}
        refused = manage(rental, "hand-over", body)

        assert (refused.status_code, refused.json()["code"]) == (409, "agreement_changed")
        assert not Agreement.objects.exists()

    def test_if_the_items_stay_here_nobody_has_signed(self, camera):
        """Both happen, or neither does."""
        rental = rented(camera)
        shown = read(rental)
        Asset.objects.filter(asset_tag=tags_of(rental)[0]).update(status="MAINTENANCE")

        body = {"asset_tags": tags_of(rental), "signature": signature(shown)}
        assert manage(rental, "hand-over", body).json()["code"] == "wrong_items"
        assert not Agreement.objects.exists()

    def test_something_can_stay_here(self, camera):
        rental = rented(camera)
        [tag] = tags_of(rental)

        handed = hand_over_signed(rental, without={tag: ["Charger"]}).json()

        assert handed["checkouts"][0]["parts"] == ["Battery", "Body cap"]
        agreement = Agreement.objects.get()
        assert agreement.content["items"][0]["parts"] == ["Battery", "Body cap"]

    @pytest.mark.parametrize("without", [{"CAM-X": ["Charger"]}, {"": []}, {"OTHER": ["Lens"]}])
    def test_only_what_belongs_to_their_items_can_stay_here(self, camera, without):
        rental = rented(camera)
        body = {"asset_tags": tags_of(rental), "without": without}
        assert manage(rental, "agreement", body).json()["code"] == "wrong_items"
        body = {"asset_tags": tags_of(rental), "without": {tags_of(rental)[0]: ["Lens"]}}
        assert "no part called Lens" in manage(rental, "hand-over", body).json()["detail"]

    @pytest.mark.parametrize(
        ("strokes", "is_fine"),
        [
            (PEN, True),
            ([], True),  # Not everyone can draw on a screen. Then their name counts.
            ([[1, 2]], False),
            ([[1, 2, 3]], False),
            ([[100, 1001, *PEN[0]]], False),
            ([[-1, 5, *PEN[0]]], False),
            ([PEN[0]] * 301, False),
            ("a scribble", False),
        ],
    )
    def test_only_lines_of_a_pen_are_a_signature(self, camera, strokes, is_fine):
        rental = rented(camera)
        body = {
            "asset_tags": tags_of(rental),
            "signature": signature(read(rental), strokes=strokes),
        }
        assert manage(rental, "hand-over", body).status_code == (200 if is_fine else 400)


class TestWhatIsSigned:
    def sign(self, camera) -> Agreement:
        hand_over_signed(rented(camera))
        return Agreement.objects.get()

    def test_the_database_refuses_every_change(self, signs, camera):
        agreement = self.sign(camera)
        changes = [
            "UPDATE rentals_agreement SET signed_by = 'Someone else'",
            "UPDATE rentals_agreement SET content = '{}'",
            "DELETE FROM rentals_agreement",
        ]
        for change in changes:
            with (
                pytest.raises(IntegrityError, match="never changes"),
                transaction.atomic(),
                connection.cursor() as cursor,
            ):
                cursor.execute(change)
        agreement.refresh_from_db()
        assert agreement.signed_by == "Ravi Patidar"

    def test_the_fingerprint_notices_every_letter(self, signs, camera):
        agreement = self.sign(camera)
        agreement.refresh_from_db()
        assert agreement.fingerprint == agreements.fingerprint_of_all(agreement)

        agreement.content["terms"] += "."
        assert agreement.fingerprint != agreements.fingerprint_of_all(agreement)

    def test_it_stays_as_it_was(self, signs, camera):
        agreement = self.sign(camera)
        Customer.objects.update(full_name="Ravi P.")
        camera.parts = []
        camera.save()

        path = link(agreement.rental.link_token, f"agreements/{agreement.pk}/")
        copy = api(None).get(path).json()

        assert copy["content"]["customer"]["name"] == "Ravi Patidar"
        assert copy["content"]["items"][0]["parts"] == PARTS
        assert copy["strokes"] == PEN
        assert copy["fingerprint"] == agreement.fingerprint

    def test_only_the_customers_own_link_opens_it(self, signs, camera):
        agreement = self.sign(camera)
        other = rented(camera, first=10, last=11)
        for token in ("made-up", other.link_token):
            assert api(None).get(link(token, f"agreements/{agreement.pk}/")).status_code == 404

    def test_it_goes_when_the_company_does(self, signs, camera):
        agreement = self.sign(camera)
        erase_company(agreement.company_id)
        assert not Agreement.objects.exists()


@pytest.mark.usefixtures("signs")
class TestSigningAtHome:
    def page(self, token):
        return api(None).get(link(token)).json()

    def sign(self, token, **other):
        shown = api(None).get(link(token, "agreement/")).json()
        return api(None).post(link(token, "agreement/"), signature(shown, **other))

    def test_then_nobody_waits_at_the_counter(
        self, camera, django_capture_on_commit_callbacks, mailoutbox
    ):
        rental = paid_rental(camera)
        token = rental.link_token
        assert self.page(token)["can_sign"] is True
        mailoutbox.clear()

        with django_capture_on_commit_callbacks(execute=True):
            signed = self.sign(token).json()

        assert signed["can_sign"] is False
        assert signed["agreements"][0]["witness"] is None
        agreement = Agreement.objects.get()
        assert agreement.ip_address == "127.0.0.1"
        [email] = mailoutbox
        assert f"/rental/{token}/agreement/{agreement.pk}" in email.body
        assert agreement.fingerprint in email.body
        assert hand_over(rental).json()["status"] == "OUT"

    def test_it_has_to_be_about_the_items_that_they_take(self, camera):
        rental = paid_rental(camera)
        self.sign(rental.link_token)
        [mine] = tags_of(rental)
        other = camera.items.exclude(asset_tag=mine).get().asset_tag

        assert read(rental)["is_signed"] is True
        assert read(rental, [other])["is_signed"] is False
        assert hand_over(rental, [other]).json()["code"] == "signature_needed"
        assert hand_over_signed(rental, [other]).json()["status"] == "OUT"
        # Both are kept, and the newest one counts.
        booked = [one.content["items"][0]["tag"] for one in Agreement.objects.all()]
        assert booked == [other, mine]

    def test_new_terms_or_a_new_address_do_not_make_them_sign_again(self, camera, signs):
        rental = paid_rental(camera)
        self.sign(rental.link_token)
        signs.terms, signs.address = "Nobody else may use the items.", "15 Vijay Nagar"
        signs.save()

        assert self.page(rental.link_token)["can_sign"] is False
        assert hand_over(rental).json()["status"] == "OUT"

    def test_more_days_do(self, camera):
        rental = paid_rental(camera)
        self.sign(rental.link_token)
        assert manage(rental, "extend", {"last_day": day(4)}).status_code == 200
        assert self.page(rental.link_token)["can_sign"] is True

    def test_there_is_nothing_to_sign_twice_or_too_late(self, camera):
        token = paid_rental(camera).link_token
        shown = api(None).get(link(token, "agreement/")).json()
        assert self.sign(token).status_code == 200

        assert api(None).get(link(token, "agreement/")).status_code == 404
        again = api(None).post(link(token, "agreement/"), signature(shown))
        assert again.json()["code"] == "wrong_status"
        assert Agreement.objects.count() == 1


def test_a_shop_that_wants_no_signature_gets_none(shop, camera):  # noqa: F811
    rental = paid_rental(camera)
    assert api(None).get(link(rental.link_token)).json()["can_sign"] is False
    assert api(None).get(link(rental.link_token, "agreement/")).status_code == 404
    assert hand_over(rental).json()["agreements"] == []


class TestTheId:
    def check(self, customer, person=None, **other):
        body = {"kind": "DRIVING", "ending": "4821"} | other
        return api(person or make_manager()).post(f"/api/v1/customers/{customer}/id-check/", body)

    def test_nobody_gets_anything_before_someone_has_seen_it(self, checks_ids, camera):
        manager = make_manager()
        rental = rented(camera)
        assert hand_over(rental).json()["code"] == "id_needed"

        seen = self.check(rental.customer_id, manager, ending="48xy").json()["id_check"]

        assert (seen["kind"], seen["ending"]) == ("DRIVING", "48XY")
        assert seen["seen_by"] == manager.full_name
        assert hand_over(rental).json()["customer"]["id_check"]["ending"] == "48XY"
        # Once is enough. Next time, they're someone we know.
        bring_back(rental)
        assert hand_over(rented(camera, customer=rental.customer_id)).status_code == 200

    @pytest.mark.parametrize("ending", ["234123412346", "123", "", "12 4", "١٢٣٤", "12-4"])
    def test_only_four_characters_are_ever_saved(self, camera, ending):
        customer = rented(camera).customer_id
        assert self.check(customer, ending=ending).status_code == 400
        assert Customer.objects.get().id_ending == ""

    def test_members_have_nothing_to_do_with_it(self, camera):
        customer = rented(camera).customer_id
        member = make_member()
        assert self.check(customer, member).status_code == 403
        assert api(member).get(f"/api/v1/customers/{customer}/id-photos/").status_code == 403

    @pytest.mark.django_db(transaction=True)
    def test_photos_are_for_managers_and_the_history_knows_who_looked(self, camera):
        manager = make_manager()
        customer = rented(camera).customer_id
        photo = upload(manager)
        answer = self.check(customer, manager, photos=[photo]).json()
        assert answer["id_check"]["has_photos"] is True
        prepare_photo(photo)

        [shown] = api(manager).get(f"/api/v1/customers/{customer}/id-photos/").json()

        assert parse_qs(urlsplit(shown["url"]).query)["X-Amz-Expires"] == ["300"]
        file = urllib3.request("GET", shown["url"])
        assert Image.open(BytesIO(file.data)).format == "WEBP"
        assert file.headers["Cache-Control"] == "no-store", "it mustn't stay on the computer"
        looked = Event.objects.get(type="customer.id_looked_at")
        assert (looked.actor, looked.data["customer_name"]) == (manager, "Ravi Patidar")
        assert "4821" not in str(list(Event.objects.values_list("data", flat=True)))

    def test_a_photo_of_something_else_can_not_be_used(self, camera):
        customer = rented(camera).customer_id
        theirs = upload(make_manager())
        assert self.check(customer, photos=[theirs]).json()["code"] == "photo_not_found"
        assert Customer.objects.get().id_seen_at is None

    def test_new_photos_replace_the_old_ones(self, camera):
        manager = make_manager()
        rental = rented(camera)
        for content in (picture(), picture(width=800, height=500)):
            photo = upload(manager, content)
            self.check(rental.customer_id, manager, photos=[photo])
            prepare_photo(photo)
        assert Photo.objects.count() == 1
        assert files_of(rental.company_id) == ["large", "small"]

    def test_a_customer_can_ask_us_to_forget_it(self, camera):
        manager = make_manager()
        rental = rented(camera)
        photo = upload(manager)
        self.check(rental.customer_id, manager, photos=[photo])
        prepare_photo(photo)

        path = f"/api/v1/customers/{rental.customer_id}/id-check/"
        assert api(manager).delete(path).json()["id_check"] is None

        customer = Customer.objects.get()
        assert (customer.id_kind, customer.id_ending, customer.id_seen_by) == ("", "", None)
        assert files_of(rental.company_id) == []

    def test_photos_go_a_month_after_everything_is_back(self, camera):
        manager = make_manager()
        rental = rented(camera)
        photo = upload(manager)
        self.check(rental.customer_id, manager, photos=[photo])
        prepare_photo(photo)
        Photo.objects.update(created_at=in_days(-90))

        def still_there() -> bool:
            tidy_photos()
            forget_old_ids()
            return Photo.objects.exists()

        hand_over(rental)
        assert still_there(), "it's with the customer"
        bring_back(rental)
        assert still_there(), "nobody has looked at the items yet"
        manage(rental, "close", {"pay_back_by": "cash"})
        assert still_there(), "it was closed just now"
        Rental.objects.update(ended_at=in_days(-29))
        assert still_there()
        Rental.objects.update(ended_at=in_days(-31))

        assert not still_there()
        assert files_of(rental.company_id) == []
        # We still know that someone has seen it, and which one it was.
        assert Customer.objects.get().id_ending == "4821"

    def test_a_photo_without_a_rental_goes_too(self, camera):
        manager = make_manager()
        rental = rented(camera)
        self.check(rental.customer_id, manager, photos=[upload(manager)])
        manage(rental, "cancel", {"pay_back_by": "cash"})
        Photo.objects.update(created_at=in_days(-31))
        Rental.objects.update(ended_at=in_days(-31))
        forget_old_ids()
        assert not Photo.objects.exists()


class TestParts:
    def test_what_is_missing_is_written_down(self, camera):
        rental = rented(camera)
        handed = hand_over(rental).json()
        assert handed["checkouts"][0]["parts"] == PARTS

        checkout = CheckOut.objects.get()
        body = {"missing": ["Charger", "Battery"]}
        path = f"/api/v1/checkouts/{checkout.pk}/return/"
        assert api(make_manager()).post(path, body).json()["missing"] == ["Battery", "Charger"]

        found = api(make_manager()).get(f"/api/v1/rentals/{rental.reference}/").json()
        assert found["checkouts"][0]["missing"] == ["Battery", "Charger"]
        returned = Event.objects.get(type="checkout.returned")
        assert returned.data["missing"] == ["Battery", "Charger"]

    def test_only_what_went_along_can_be_missing(self, camera):
        rental = rented(camera)
        [tag] = tags_of(rental)
        manage(rental, "hand-over", {"asset_tags": [tag], "without": {tag: ["Charger"]}})
        path = f"/api/v1/checkouts/{CheckOut.objects.get().pk}/return/"

        refused = api(make_manager()).post(path, {"missing": ["Charger"]})

        assert refused.json()["code"] == "unknown_part"
        assert CheckOut.objects.get().returned_at is None

    def test_customers_see_what_comes_with_it(self, shop, camera):  # noqa: F811
        address = f"/api/v1/shops/{shop.company.slug}/products/"
        assert api(None).get(address).json()[0]["parts"] == PARTS


def test_the_demo_shows_how_it_works():
    company = create_demo_company().company
    signed = Agreement.objects.filter(company=company)
    assert (
        signed.count()
        == Rental.objects.filter(company=company).exclude(status__in=["CONFIRMED", "HELD"]).count()
    )
    assert all(one.fingerprint == agreements.fingerprint_of_all(one) for one in signed)
    assert all(one.signed_at < one.rental.ends_at + timedelta(days=1) for one in signed)
    customers = Customer.objects.filter(company=company)
    assert customers.exclude(id_seen_at=None).exists()
    assert customers.filter(id_seen_at=None).exists(), "a visitor can try it with this one"
