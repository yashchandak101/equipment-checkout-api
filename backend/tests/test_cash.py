"""The cash box: what should be in it, what really is, and who took something out."""

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from events.models import Event
from money import books, cash
from money.models import CashChange, Provider, Refund
from rentals import services
from rentals.models import Rental, shop_of

from .factories import api, home, make_company, make_manager, make_member
from .test_races import all_at_once
from .test_rentals import day, make_product, manage

pytestmark = pytest.mark.django_db
URL = "/api/v1/money/cash/"


@pytest.fixture
def manager():
    shop_of(home())
    return make_manager(full_name="Meera Iyer")


def box(manager):
    return api(manager).get(URL).json()


def count(manager, counted, expected=None, note=""):
    expected = box(manager)["expected"] if expected is None else expected
    data = {"counted": counted, "expected": expected, "note": note}
    return api(manager).post(f"{URL}count/", data)


def move(manager, kind, amount, note=""):
    return api(manager).post(f"{URL}move/", {"kind": kind, "amount": amount, "note": note})


def customer_pays(manager, amount, provider="cash"):
    product = make_product(f"Camera {Rental.objects.count()}", deposit=0)
    data = {
        "lines": [{"product": product.slug, "quantity": 1}],
        "first_day": day(1),
        "last_day": day(3),
        "customer": {"full_name": "Kabir Shah", "phone": "98260 00000"},
    }
    rental = api(manager).post("/api/v1/rentals/", data).json()["reference"]
    answer = api(manager).post(
        f"/api/v1/rentals/{rental}/payments/", {"amount": amount, "provider": provider}
    )
    assert answer.status_code == 200, answer.json()
    return Rental.objects.get(reference=rental)


def balances():
    return {name: amount for name, amount in books.balances(home().pk).items() if amount}


class TestCounting:
    def test_the_first_count_is_what_the_shop_starts_with(self, manager):
        """Nothing is missing. That's only the change in the box, and it's the owner's."""
        answer = count(manager, 2000_00)
        assert answer.status_code == 201, answer.json()
        assert (answer.json()["amount"], answer.json()["left"]) == (2000_00, 2000_00)
        assert balances() == {"cash": 2000_00, "owner": -2000_00}

    def test_something_is_missing(self, manager):
        count(manager, 2000_00)
        customer_pays(manager, 1000_00)
        assert box(manager)["expected"] == 3000_00
        answer = count(manager, 2950_00, note="Maybe the tea")
        assert answer.json()["amount"] == -50_00
        assert balances()["cash_difference"] == 50_00
        now = box(manager)
        # The next day starts with what's really there.
        assert now["expected"] == 2950_00
        assert now["last_count"]["by"] == "Meera Iyer"
        assert now["last_count"]["note"] == "Maybe the tea"
        assert set(now["since_then"].values()) == {0}

    def test_when_it_fits_the_books_have_nothing_to_write(self, manager):
        count(manager, 2000_00)
        entries = len(api(manager).get("/api/v1/money/entries/").json()["results"])
        assert count(manager, 2000_00).json()["amount"] == 0
        assert len(api(manager).get("/api/v1/money/entries/").json()["results"]) == entries
        # But it's in the list: someone did count.
        assert len(api(manager).get(f"{URL}changes/").json()["results"]) == 2

    def test_someone_pays_while_it_is_counted(self, manager):
        count(manager, 2000_00)
        seen = box(manager)["expected"]
        customer_pays(manager, 500_00)
        answer = count(manager, 2000_00, expected=seen)
        assert (answer.status_code, answer.json()["code"]) == (409, "cash_changed")
        assert box(manager)["expected"] == 2500_00

    def test_why_there_should_be_so_much(self, manager):
        count(manager, 2000_00)
        first = customer_pays(manager, 1000_00)
        customer_pays(manager, 700_00, provider="upi")
        move(manager, "SPENT", -120_00, "Gaffer tape")
        move(manager, "BANK", -500_00)
        manage(first, "cancel", {"pay_back_by": "cash"})
        now = box(manager)
        assert now["since_then"] == {
            "from_customers": 1000_00,
            "back_to_customers": -1000_00,
            "taken_or_put_in": -620_00,
        }
        assert now["expected"] == 2000_00 + sum(now["since_then"].values())
        assert now["today"] == [
            {"provider": "cash", "count": 1, "amount": 1000_00},
            {"provider": "upi", "count": 1, "amount": 700_00},
        ]

    def test_a_payment_that_was_a_mistake_never_came(self, manager):
        rental = customer_pays(manager, 1000_00, provider="upi")
        payment = rental.payments.get()
        manage(rental, f"payments/{payment.pk}/undo")
        assert box(manager)["today"] == []


class TestMoving:
    def test_where_it_goes(self, manager):
        count(manager, 5000_00)
        assert move(manager, "BANK", -3000_00).json()["left"] == 2000_00
        move(manager, "SPENT", -150_00, "Batteries")
        move(manager, "OWNER", -500_00)
        move(manager, "BANK", 1000_00, "Change")
        assert balances() == {
            "cash": 2350_00,
            "bank": 2000_00,
            "expenses": 150_00,
            "owner": -4500_00,
        }
        kinds = [row["kind"] for row in api(manager).get(f"{URL}changes/").json()["results"]]
        assert kinds == ["BANK", "OWNER", "SPENT", "BANK", "COUNTED"]

    def test_nobody_can_take_more_than_there_is(self, manager):
        count(manager, 100_00)
        answer = move(manager, "BANK", -100_01)
        assert (answer.status_code, answer.json()["code"]) == (409, "not_enough_cash")
        assert move(manager, "BANK", -100_00).status_code == 201

    @pytest.mark.parametrize(
        ("kind", "amount", "note", "field"),
        [
            ("SPENT", -100, "", "note"),
            ("SPENT", 100, "Tape", "amount"),
            ("BANK", 0, "", "amount"),
            ("COUNTED", 100, "", "kind"),
        ],
    )
    def test_what_makes_no_sense(self, manager, kind, amount, note, field):
        count(manager, 100_00)
        answer = move(manager, kind, amount, note)
        assert answer.status_code == 400
        assert set(answer.json()["errors"]) == {field}


class TestWhoAndWhen:
    def test_the_history_says_who_it_was(self, manager):
        count(manager, 2000_00)
        move(manager, "SPENT", -100_00, "Tape")
        events = Event.objects.filter(type__startswith="cash.").order_by("pk")
        assert [(event.type, event.actor) for event in events] == [
            ("cash.counted", manager),
            ("cash.moved", manager),
        ]
        assert events[1].data["note"] == "Tape"

    def test_it_never_changes_afterwards(self, manager):
        count(manager, 2000_00)
        for change in (
            lambda: CashChange.objects.update(amount=0),
            lambda: CashChange.objects.all().delete(),
        ):
            with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
                change()

    def test_only_managers_and_only_their_own_box(self, manager):
        count(manager, 2000_00)
        member = make_member()
        assert api(member).get(URL).status_code == 403
        assert count(member, 0, expected=0).status_code == 403
        assert move(member, "BANK", -1).status_code == 403
        rival = make_manager(company=make_company("rival"))
        assert box(rival)["expected"] == 0

    def test_sending_it_twice_counts_once(self, manager):
        headers = {"Idempotency-Key": "a-slow-connection"}
        data = {"counted": 2000_00, "expected": 0, "note": ""}
        answers = [api(manager).post(f"{URL}count/", data, headers=headers) for _ in range(2)]
        assert [answer.status_code for answer in answers] == [201, 201]
        assert CashChange.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_people_who_count_together_correct_it_once():
    manager = make_manager()
    cash.count(home().pk, 1000_00, expected=0, note="", by=manager)

    def one():
        try:
            return cash.count(home().pk, 900_00, expected=1000_00, note="", by=manager).amount
        except Exception as error:
            return error.code

    results = all_at_once([one, one])
    assert sorted(results, key=str) == [-100_00, "cash_changed"]
    assert cash.in_the_box(home().pk) == 900_00


class TestWhatStillHasToGoBack:
    def test_the_money_page_says_who_is_waiting(self, manager):
        rental = customer_pays(manager, 1000_00)
        manage(rental, "cancel")
        [waiting] = api(manager).get("/api/v1/money/").json()["to_give_back"]
        assert (waiting["rental"], waiting["customer_name"], waiting["amount"]) == (
            rental.reference,
            "Kabir Shah",
            1000_00,
        )
        refund = Refund.objects.get()
        services.paid_back_by_hand(refund, provider=Provider.CASH, actor=manager)
        assert api(manager).get("/api/v1/money/").json()["to_give_back"] == []

    def test_also_when_the_bank_refused_it(self, manager):
        rental = customer_pays(manager, 1000_00)
        manage(rental, "cancel")
        Refund.objects.update(status="FAILED", created_at=timezone.now())
        [waiting] = api(manager).get("/api/v1/money/").json()["to_give_back"]
        assert waiting["status"] == "FAILED"
