"""What a shop writes to its customers, and who did that already."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from companies.demo import create_demo_company
from rentals import messages
from rentals.messages import whatsapp_number
from rentals.models import Contact, Rental
from rentals.tasks import tell_who_is_late

from .factories import api, home, in_days, make_manager, make_member
from .test_counter import cash, made, shop  # noqa: F401  (the fixture opens the shop)
from .test_rentals import bring_back, hand_over, link, make_product, manage, paid_rental

pytestmark = pytest.mark.django_db


def rented(**options):
    return made(make_product(name="Sony FX3"), payment=cash(7360_00), **options)


def offered(rental):
    path = f"/api/v1/rentals/{rental.reference}/messages/"
    return api(make_manager()).get(path).json()


def names(rental):
    return [message["about"] for message in offered(rental)]


@pytest.mark.parametrize(
    ("typed", "number"),
    [
        ("98930 44556", "919893044556"),
        ("098930-44556", "919893044556"),
        ("+91-98930-44556", "919893044556"),
        ("0091 98930 44556", "919893044556"),
        ("919893044556", "919893044556"),
        ("0731 255 0100", "917312550100"),
        ("+971 50 123 4567", "971501234567"),
    ],
)
def test_numbers_get_the_country_that_people_leave_out(typed, number):
    assert whatsapp_number(typed) == number


class TestWhatFitsNow:
    def test_the_first_one_is_what_they_need_to_hear(self):
        rental = rented()
        assert names(rental) == ["Your booking", "Something else"]
        hand_over(rental)
        assert names(rental) == ["When it has to be back", "Something else"]
        two_days_ago = in_days(-2)
        Rental.objects.update(
            first_day=two_days_ago.date(), last_day=two_days_ago.date(), ends_at=two_days_ago
        )
        assert names(rental) == ["It's late", "Something else"]
        bring_back(rental)
        assert names(rental) == ["Something else"]
        manage(rental, "close", {"pay_back_by": "cash"})
        assert names(rental) == ["Your money back", "Something else"]

    def test_money_and_signatures(self, shop):  # noqa: F811
        shop.needs_signature = True
        shop.save()
        rental = made(make_product(), payment=cash(1000_00))
        assert names(rental) == [
            "Your booking",
            "Sign the agreement",
            "What's still open",
            "Something else",
        ]
        text = offered(rental)[2]["text"]
        assert text.startswith("Hi Ravi, this is Home.\n\n₹6,360 is still open for Sony FX3")

    def test_the_link_opens_whatsapp_with_the_text(self):
        customer = {"full_name": "R&D ?text=Hi #1", "phone": "98930 44556"}
        first = offered(rented(customer=customer))[0]
        address = urlsplit(first["whatsapp"])
        assert (address.netloc, address.path) == ("wa.me", "/919893044556")
        assert parse_qs(address.query) == {"text": [first["text"]]}
        assert first["text"].startswith("Hi R&D, this is Home.")

    def test_the_late_ones_have_a_list_of_their_own(self):
        rental = rented()
        late = "/api/v1/rentals/?late=true"
        hand_over(rental)
        assert api(make_manager()).get(late).json()["results"] == []
        Rental.objects.update(ends_at=timezone.now() - timedelta(minutes=1))
        [row] = api(make_manager()).get(late).json()["results"]
        assert (row["reference"], row["last_contact"]) == (rental.reference, None)
        bring_back(rental)
        assert api(make_manager()).get(late).json()["results"] == []

    def test_it_says_how_late(self):
        rental = rented()
        hand_over(rental)
        for days, text in [(0, "earlier today"), (1, "a day ago"), (3, "3 days ago")]:
            last = timezone.localdate(timezone=ZoneInfo(home().timezone)) - timedelta(days=days)
            Rental.objects.update(
                first_day=last, last_day=last, ends_at=timezone.now() - timedelta(minutes=1)
            )
            assert f"should have been back {text}. When" in offered(rental)[0]["text"]
        assert "Every day until then costs ₹1,000 plus GST." in offered(rental)[0]["text"]

    def test_a_demo_never_writes_to_a_stranger(self):
        """Its phone numbers are made up, and someone may really have them."""
        company = create_demo_company().company
        for rental in Rental.objects.filter(company=company):
            for message in messages.messages_for(rental):
                assert message.whatsapp.startswith("https://wa.me/?text=")
        page = api(None).get(f"/api/v1/shops/{company.slug}/").json()
        assert page["whatsapp"].startswith("https://wa.me/?text=")


class TestWhoDidItAlready:
    def test_colleagues_see_it(self):
        rental = rented()
        manager = make_manager()
        path = f"/api/v1/rentals/{rental.reference}/contacts/"
        body = {"way": "CALL", "about": "It's late", "note": "Brings it back tomorrow at 10"}

        found = api(manager).post(path, body).json()

        [call] = found["contacts"]
        assert (call["by"], call["note"]) == (manager.full_name, "Brings it back tomorrow at 10")
        [row] = api(make_manager()).get("/api/v1/rentals/?late=false").json()["results"]
        assert row["last_contact"] == call["at"] == found["last_contact"]

    def test_emails_are_in_the_list_too(self, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            rental = paid_rental(make_product())
        contact = Contact.objects.get()
        assert (contact.rental, contact.way, contact.by) == (rental, "EMAIL", None)
        assert contact.about == "Your rental is confirmed"

    def test_nobody_can_pretend_that_kitroom_wrote(self):
        rental = rented()
        path = f"/api/v1/rentals/{rental.reference}/contacts/"
        answer = api(make_manager()).post(path, {"way": "EMAIL", "about": "Something"})
        assert answer.status_code == 400
        assert api(make_member()).post(path, {"way": "CALL", "about": "x"}).status_code == 403

    def test_someone_without_an_email_has_an_empty_list(self, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            rented()
        assert not Contact.objects.exists()


class TestBeingLate:
    @pytest.fixture
    def at(self, monkeypatch):
        """A time on the day after everything had to be back."""

        def go(rental, hour, days=1):
            zone = ZoneInfo(home().timezone)
            moment = timezone.localtime(timezone=zone).replace(hour=hour, minute=30)
            last = moment.date() - timedelta(days=days)
            Rental.objects.filter(pk=rental.pk).update(
                first_day=last, last_day=last, ends_at=moment - timedelta(hours=hour + 4)
            )
            monkeypatch.setattr("rentals.tasks.timezone.now", lambda: moment)

        return go

    def test_they_hear_it_once_on_the_morning_after(self, at, mailoutbox):
        rental = paid_rental(make_product())
        hand_over(rental)
        mailoutbox.clear()

        at(rental, hour=7)
        tell_who_is_late()
        assert mailoutbox == [], "nobody wants that at half past seven"
        at(rental, hour=9)
        tell_who_is_late()
        tell_who_is_late()

        [email] = mailoutbox
        assert email.subject.startswith("Your rental should be back by now")
        assert Contact.objects.first().about == "Your rental should be back by now"

    def test_not_if_everything_is_back(self, at, mailoutbox):
        rental = paid_rental(make_product())
        hand_over(rental)
        bring_back(rental)
        mailoutbox.clear()
        at(rental, hour=10)
        tell_who_is_late()
        assert mailoutbox == []


def test_customers_can_write_to_the_shop(shop):  # noqa: F811
    token = paid_rental(make_product()).link_token
    assert api(None).get(link(token)).json()["whatsapp"] is None

    shop.whatsapp = "98260 12345"
    shop.save()

    address = urlsplit(api(None).get(link(token)).json()["whatsapp"])
    assert address.path == "/919826012345"
    [text] = parse_qs(address.query)["text"]
    assert text == f"Hi, it's about my rental {Rental.objects.get().reference}."
