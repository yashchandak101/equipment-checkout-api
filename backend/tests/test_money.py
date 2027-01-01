"""Payment providers, payouts, and books that nobody can rewrite."""

import base64
import json
from datetime import timedelta

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from common.sealing import seal, unseal
from money import books, payouts
from money.invoices import financial_year
from money.models import (
    Account,
    Entry,
    Mismatch,
    Payment,
    PaymentAccount,
    Payout,
    Posting,
    PracticeOrder,
    PracticeRefund,
    Refund,
)
from money.providers import razorpay
from money.services import send_refund
from money.tasks import check_payouts, send_due_refunds
from rentals.models import Rental

from .factories import api, home, make_manager, make_member, make_owner
from .test_rentals import hold, link, make_product, paid_rental, rental_of, send_refunds, shop

pytestmark = pytest.mark.django_db
__all__ = ["shop"]


@pytest.fixture(autouse=True)
def practice_money(settings):
    settings.PRACTICE_PAYMENTS = True


class TestTheBooks:
    def record(self, postings, source="test"):
        """The way it ends a request: PostgreSQL checks when the transaction is over."""
        with transaction.atomic():
            books.record(home().pk, Entry.Kind.PAID, source, postings)
            transaction.get_connection().check_constraints()

    def test_refuse_an_entry_that_does_not_balance(self):
        with pytest.raises(DatabaseError, match="add up to 1, not to zero"):
            self.record({Account.BANK: 101, Account.RENT: -100})
        with pytest.raises(DatabaseError, match="has 0 postings"):
            self.record({})
        self.record({Account.BANK: 100, Account.RENT: -100})
        assert books.balances(home().pk)["bank"] == 100

    def test_refuse_the_same_thing_twice(self):
        self.record({Account.BANK: 100, Account.RENT: -100})
        with pytest.raises(DatabaseError, match="entry_once_per_source"):
            self.record({Account.BANK: 100, Account.RENT: -100})

    @pytest.mark.parametrize("change", ["update", "delete"])
    @pytest.mark.parametrize("model", [Entry, Posting])
    def test_can_not_be_rewritten(self, model, change):
        self.record({Account.BANK: 100, Account.RENT: -100})
        with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
            rows = model.objects.all()
            rows.update(company=home()) if change == "update" else rows._raw_delete("default")

    def test_financial_years_start_in_april(self):
        assert financial_year(timezone.datetime(2027, 3, 31).date()) == "26-27"
        assert financial_year(timezone.datetime(2027, 4, 1).date()) == "27-28"


class FakeRazorpay:
    """Answers like Razorpay's API, and remembers what it was asked."""

    def __init__(self, monkeypatch):
        self.calls = []
        self.answers = {}
        monkeypatch.setattr(razorpay.http, "request", self.request)

    def request(self, method, url, json=None, headers=None):
        path = url.removeprefix(razorpay.API)
        self.calls.append((method, path, json, headers))
        status, body = self.answers[method, path.split("?")[0]]
        return FakeAnswer(status, body)


class FakeAnswer:
    def __init__(self, status, body):
        self.status, self.body = status, body

    def json(self):
        return self.body


class TestRazorpay:
    @pytest.fixture
    def bank(self, monkeypatch, shop):
        PaymentAccount.objects.create(
            company=home(),
            provider="razorpay",
            key_id="rzp_test_abc",
            key_secret=seal("key-secret"),
            webhook_secret=seal("webhook-secret"),
        )
        bank = FakeRazorpay(monkeypatch)
        bank.answers["POST", "/orders"] = 200, {"id": "order_1"}
        return bank

    def start(self):
        token = hold(make_product())
        answer = api(None).post(link(token, "pay/"))
        assert answer.status_code == 200, answer.json()
        return token, answer.json()

    def webhook(self, body, secret="webhook-secret"):
        raw = json.dumps(body).encode()
        return api(None).generic(
            "POST",
            "/api/v1/payment-webhooks/home/razorpay/",
            raw,
            content_type="application/json",
            headers={"X-Razorpay-Signature": razorpay.signature(raw, secret)},
        )

    def captured(self, amount):
        entity = {"id": "pay_1", "order_id": "order_1", "amount": amount}
        return {"event": "payment.captured", "payload": {"payment": {"entity": entity}}}

    def test_paying_in_the_browser(self, bank):
        token, start = self.start()
        assert start["details"]["key"] == "rzp_test_abc"
        [(_, _, order, headers)] = bank.calls
        assert order["amount"] == rental_of(token).total
        assert (
            headers["authorization"].split()[1]
            == base64.b64encode(b"rzp_test_abc:key-secret").decode()
        )

        proof = {"order_number": "order_1", "payment_number": "pay_1"}
        wrong = proof | {"signature": razorpay.signature("order_1|pay_1", "someone-else")}
        assert api(None).post(link(token, "paid/"), wrong).json()["code"] == "invalid_signature"
        right = proof | {"signature": razorpay.signature("order_1|pay_1", "key-secret")}
        assert api(None).post(link(token, "paid/"), right).json()["status"] == "CONFIRMED"

    def test_a_webhook_confirms_the_rental_too(self, bank):
        token, _ = self.start()
        message = self.captured(rental_of(token).total)
        assert self.webhook(message, secret="wrong").json()["code"] == "invalid_signature"
        assert rental_of(token).status == "HELD"
        assert self.webhook(message).status_code == 204
        assert self.webhook(message).status_code == 204
        assert rental_of(token).status == "CONFIRMED"

    def test_other_messages_change_nothing(self, bank):
        token, _ = self.start()
        assert self.webhook({"event": "payment.failed", "payload": {}}).status_code == 204
        assert self.webhook(self.captured(amount=100)).status_code == 204
        assert rental_of(token).status == "HELD"

    def test_when_razorpay_is_down_the_customer_can_try_again(self, bank):
        bank.answers["POST", "/orders"] = 503, {}
        token = hold(make_product())
        answer = api(None).post(link(token, "pay/"))
        assert (answer.status_code, answer.json()["code"]) == (503, "provider_unavailable")
        bank.answers["POST", "/orders"] = 200, {"id": "order_1"}
        assert api(None).post(link(token, "pay/")).status_code == 200

    def test_a_refund_is_tried_until_it_works_and_paid_once(self, bank):
        token, _ = self.start()
        rental = rental_of(token)
        self.webhook(self.captured(rental.total))
        api(None).post(link(token, "cancel/"))
        refund = Refund.objects.get()

        bank.answers["POST", "/payments/pay_1/refund"] = 500, {}
        send_refund(refund.pk)
        refund.refresh_from_db()
        assert (refund.status, refund.attempts) == ("PENDING", 1)

        bank.answers["POST", "/payments/pay_1/refund"] = 200, {"id": "rfnd_1"}
        send_due_refunds()
        assert len(bank.calls) == 2, "it isn't due yet"
        Refund.objects.update(next_attempt_at=timezone.now())
        send_due_refunds()
        send_due_refunds()
        refund.refresh_from_db()
        assert (refund.status, refund.refund_number) == ("DONE", "rfnd_1")
        keys = [headers["X-Refund-Idempotency"] for *_, headers in bank.calls[1:]]
        assert keys == [str(refund.pk)] * 2

    def test_a_refund_that_can_not_work_asks_for_help(self, bank):
        token, _ = self.start()
        self.webhook(self.captured(rental_of(token).total))
        api(None).post(link(token, "cancel/"))
        bank.answers["POST", "/payments/pay_1/refund"] = (
            400,
            {"error": {"description": "Your account has no money."}},
        )
        send_due_refunds()
        refund = Refund.objects.get()
        assert (refund.status, refund.last_error) == (
            "FAILED",
            "Razorpay said: Your account has no money.",
        )
        assert api(make_manager()).get("/api/v1/money/").json()["refunds_failed"] == 1

    def test_a_payout_report(self, bank):
        token, _ = self.start()
        total = rental_of(token).total
        self.webhook(self.captured(total))
        fee = total * 2 // 100
        rows = [
            {
                "settlement_id": "setl_1",
                "type": "payment",
                "entity_id": "pay_1",
                "amount": total,
                "credit": total - fee,
                "debit": 0,
                "fee": fee,
            },
        ]
        bank.answers["GET", "/settlements/recon/combined"] = 200, {"items": rows}
        check_payouts()
        assert Payout.objects.get().amount == total - fee
        money = books.balances(home().pk)
        assert (money["provider"], money["bank"], money["provider_cost"]) == (0, total - fee, fee)
        assert Payment.objects.get().payout is not None

    def test_someone_who_pays_while_the_account_is_disconnected_is_told(self, bank):
        token, _ = self.start()
        PaymentAccount.objects.all().delete()
        proof = {
            "order_number": "order_1",
            "payment_number": "pay_1",
            "signature": razorpay.signature("order_1|pay_1", "key-secret"),
        }
        for answer in (
            api(None).post(link(token, "pay/")),
            api(None).post(link(token, "paid/"), proof),
        ):
            assert (answer.status_code, answer.json()["code"]) == (503, "provider_unavailable")
        assert self.webhook(self.captured(rental_of(token).total)).status_code == 404
        assert rental_of(token).status == "HELD"

    def test_refunds_wait_for_the_account_to_come_back_and_then_ask_for_help(self, bank):
        token, _ = self.start()
        self.webhook(self.captured(rental_of(token).total))
        api(None).post(link(token, "cancel/"))
        PaymentAccount.objects.all().delete()
        for attempt in range(1, 8):
            assert Refund.objects.get().status == "PENDING"
            Refund.objects.update(next_attempt_at=timezone.now())
            send_due_refunds()
            assert Refund.objects.get().attempts == attempt
        refund = Refund.objects.get()
        assert refund.status == "FAILED"
        assert "disconnected" in refund.last_error


class TestPayouts:
    def tomorrow(self):
        return (timezone.now() + timedelta(days=1)).date()

    def test_every_rupee_arrives_in_the_bank_once(self, shop):
        rental = paid_rental(make_product(), first=5, last=6)
        paid_rental(make_product("Tripod"), email="b@example.com")
        api(None).post(link(rental.link_token, "cancel/"))
        send_refunds()
        for _ in range(2):
            payouts.check(home().pk, "practice", self.tomorrow())
        money = books.balances(home().pk)
        assert money["provider"] == 0
        assert money["bank"] + money["provider_cost"] == -money["advances"] == rental.total
        assert not Mismatch.objects.exists()

    def test_differences_are_noticed(self, shop):
        rental = paid_rental(make_product())
        order = PracticeOrder.objects.get()
        # Someone paid back by hand, in the bank's own dashboard.
        PracticeRefund.objects.create(
            company=home(), key="by hand", order=order, refund_number="rfnd_hand", amount=100
        )
        # And something in our own records is wrong.
        Payment.objects.update(amount=rental.total - 1)
        payouts.check(home().pk, "practice", self.tomorrow())
        found = {(row.kind, row.number, row.ours, row.theirs) for row in Mismatch.objects.all()}
        assert found == {
            ("UNKNOWN_HERE", "rfnd_hand", None, 100),
            ("OTHER_AMOUNT", order.payment_number, rental.total - 1, rental.total),
        }

        manager = api(make_manager())
        assert manager.get("/api/v1/money/").json()["mismatches"] == 2
        [first, _] = manager.get("/api/v1/money/mismatches/").json()["results"]
        manager.post(f"/api/v1/money/mismatches/{first['id']}/solve/")
        assert manager.get("/api/v1/money/").json()["mismatches"] == 1

    def test_a_payment_that_never_reaches_the_bank_is_noticed(self, shop):
        paid_rental(make_product())
        PracticeOrder.objects.update(paid_at=timezone.now() - timedelta(days=30))
        Payment.objects.update(paid_at=timezone.now() - timedelta(days=8))
        check_payouts()
        assert Mismatch.objects.get().kind == "UNKNOWN_THERE"


class TestConnectingAnAccount:
    KEYS = {
        "key_id": "rzp_test_abc",
        "key_secret": "very-secret",
        "webhook_secret": "also-secret",
    }

    def test_the_secrets_are_sealed_and_never_come_back(self):
        owner = api(make_owner())
        answer = owner.put("/api/v1/payment-account/", self.KEYS)
        assert answer.json()["is_connected"] is True
        assert "secret" not in answer.content.decode()
        account = PaymentAccount.objects.get()
        assert "very-secret" not in account.key_secret
        assert unseal(account.key_secret) == "very-secret"
        owner.delete("/api/v1/payment-account/")
        assert owner.get("/api/v1/payment-account/").json()["is_connected"] is False

    def test_only_the_owner_connects_one(self):
        for person in (make_manager(), make_member()):
            assert api(person).put("/api/v1/payment-account/", self.KEYS).status_code == 403

    def test_a_shop_can_open_before_it_can_be_paid_online(self, settings):
        settings.PRACTICE_PAYMENTS = False
        owner = api(make_owner())
        shop = owner.patch("/api/v1/shop/", {"is_open": True}).json()
        assert (shop["is_open"], shop["can_be_paid"]) == (True, False)
        owner.put("/api/v1/payment-account/", self.KEYS)
        assert owner.get("/api/v1/shop/").json()["can_be_paid"] is True


def test_managers_see_the_money_and_members_do_not(shop):
    rental = paid_rental(make_product())
    manager = api(make_manager())
    balances = {
        row["account"]: row["amount"] for row in manager.get("/api/v1/money/").json()["balances"]
    }
    assert (balances["provider"], balances["advances"]) == (rental.total, -rental.total)
    [entry] = manager.get("/api/v1/money/entries/").json()["results"]
    assert (entry["kind"], entry["rental"]) == ("PAID", rental.reference)
    for path in ("money/", "money/entries/", "rentals/", "products/", "shop/"):
        assert api(make_member()).get(f"/api/v1/{path}").status_code == 403
    assert Rental.objects.count() == 1
