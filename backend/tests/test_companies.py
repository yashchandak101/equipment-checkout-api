"""Companies never see each other's data, and never touch it."""

import re

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import IntegrityError, connection, transaction
from django.db.models import ForeignKey
from django.urls import get_resolver, resolve
from rest_framework.test import APIClient

from assistant.models import Conversation, Proposal, Turn
from companies import tenancy
from companies.checks import database_role_obeys_row_level_security
from companies.demo import create_demo_company
from companies.models import ApiKey, Company, CompanyOwned
from companies.roles import Can, Role
from companies.tenancy import Scope, for_all_companies, for_company
from core.models import Asset, CheckOut, Employee, Location
from documents.models import Document, Passage
from events.models import Event, WebhookDelivery, WebhookEndpoint
from events.services import new_event, record
from money import books
from money.models import Account, CashChange, Entry, Mismatch, Payment, Payout, Refund
from rentals.models import (
    Agreement,
    Contact,
    Customer,
    KitContent,
    LineContent,
    Product,
    Rental,
    RentalLine,
)
from reports.models import Workbook
from search.models import Change
from storeroom.models import Rack, Spot
from tracking.models import Alert, Tracker, Whereabouts, Zone

from .factories import (
    PASSWORD,
    api,
    in_days,
    make_asset,
    make_category,
    make_checkout,
    make_company,
    make_employee,
    make_manager,
    make_member,
    make_owner,
)
from .test_races import all_at_once

pytestmark = pytest.mark.django_db

OWNED = [m for m in apps.get_models() if issubclass(m, CompanyOwned)]
# Knows companies only as a number, because its rows outlive an erased one.
PROTECTED = [*OWNED, Change]


@pytest.fixture
def rival():
    """Another company, with one of everything."""
    company = make_company("rival")
    owner = make_owner(company=company, employee_code="BOSS")
    member = make_member(company=company)
    asset = make_asset(company=company, asset_tag="SECRET-1", name="Secret prototype")
    checkout = make_checkout(asset, member, due_at=in_days(-0.5), checked_out_at=in_days(-3))
    place = Location.objects.create(company=company, name="Secret lab")
    api(owner).post("/api/v1/webhooks/", {"url": "https://rival.example/hooks"})
    api(owner).post("/api/v1/api-keys/", {"name": "Secret key"})
    booking = api(owner).post(
        "/api/v1/reservations/",
        {
            "asset_tag": asset.asset_tag,
            "starts_at": in_days(5).isoformat(),
            "ends_at": in_days(6).isoformat(),
        },
    )
    product = Product.objects.create(
        company=company,
        name="Secret camera",
        slug="secret-camera",
        category=asset.category,
        daily_price=100_00,
    )
    customer = Customer.objects.create(company=company, full_name="Secret customer", state="MP")
    rental = Rental.objects.create(
        company=company,
        reference="SECRET7",
        customer=customer,
        first_day=in_days(1).date(),
        last_day=in_days(2).date(),
        starts_at=in_days(1),
        ends_at=in_days(2),
        rent=200_00,
        deposit=0,
        request_key="secret",
        held_until=in_days(1),
    )
    line = RentalLine.objects.create(
        company=company,
        rental=rental,
        product=product,
        quantity=1,
        daily_price=100_00,
        rent=200_00,
        deposit=0,
    )
    kit = Product.objects.create(
        company=company,
        name="Secret kit",
        slug="secret-kit",
        category=asset.category,
        daily_price=100_00,
    )
    KitContent.objects.create(company=company, kit=kit, product=product, quantity=1)
    LineContent.objects.create(
        company=company, line=line, product=product, quantity=1, daily_price=100_00
    )
    asset.product = product
    asset.save(update_fields=["product"])
    Contact.objects.create(company=company, rental=rental, way="CALL", about="Secret call")
    Agreement.objects.create(
        company=company,
        rental=rental,
        content={"terms": "Secret terms"},
        signed_by="Secret customer",
        signed_at=in_days(0),
        fingerprint="f" * 64,
    )
    payment = Payment.objects.create(
        company=company,
        rental=rental,
        provider="cash",
        order_number="secret-payment",
        amount=200_00,
        refunded=100_00,
        status="PAID",
        taken_by=owner,
        note="Secret envelope",
    )
    refund = Refund.objects.create(
        company=company, payment=payment, amount=100_00, reason="DEPOSIT", status="BY_HAND"
    )
    books.record(
        company.pk,
        Entry.Kind.PAID,
        "secret",
        {Account.BANK: 1, Account.RENT: -1},
        rental_id=rental.pk,
    )
    CashChange.objects.create(
        company=company, kind="SPENT", amount=-1, left=0, note="Secret lunch", by=owner
    )
    Payout.objects.create(
        company=company,
        provider="razorpay",
        payout_number="secret-payout",
        amount=1,
        charges=0,
        paid_on=in_days(0).date(),
    )
    mismatch = Mismatch.objects.create(company=company, kind="UNKNOWN_HERE", number="secret")
    tracker = Tracker.objects.create(company=company, asset=asset, key_hash="f" * 64)
    where = {"lat": 22.7, "lon": 75.8}
    Whereabouts.objects.create(company=company, tracker=tracker, measured_at=in_days(0), **where)
    zone = Zone.objects.create(
        company=company, name="Secret base", kind=Zone.Kind.HOME, radius=100, **where
    )
    alert = Alert.objects.create(
        company=company, tracker=tracker, asset=asset, kind=Alert.Kind.TAKEN, **where
    )
    rack = Rack.objects.create(company=company, name="Secret rack")
    Spot.objects.create(company=company, asset=asset, rack=rack, row=1, column=1)
    workbook = Workbook.objects.create(company=company, asked_by=owner, days=30, has_income=True)
    document = Document.objects.create(
        company=company, title="Secret rules", kind="TEXT", size=1, status="READY"
    )
    Passage.objects.create(company=company, document=document, number=1, text="The secret is 42.")
    conversation = Conversation.objects.create(company=company, person=owner, title="Secret?")
    turn = Turn.objects.create(company=company, conversation=conversation, question="Secret?")
    proposal = Proposal.objects.create(
        company=company, turn=turn, tool="return_item", arguments={"tag": "SECRET-1"}, summary="?"
    )
    return {
        "turn": turn,
        "proposal": proposal,
        "document": document,
        "workbook": workbook,
        "rack": rack,
        "tracker": tracker,
        "zone": zone,
        "alert": alert,
        "product": product,
        "customer": customer,
        "payment": payment,
        "refund": refund,
        "mismatch": mismatch,
        "company": company,
        "owner": owner,
        "asset": asset,
        "checkout": checkout,
        "place": place,
        "endpoint": WebhookEndpoint.objects.get(company=company),
        "delivery": WebhookDelivery.objects.filter(company=company).first(),
        "api_key": ApiKey.objects.get(company=company),
        "booking": booking.json()["id"],
    }


LISTS = [
    "assets/",
    "assets/?search=secret",
    "categories/",
    "locations/",
    "checkouts/",
    "checkouts/?asset_tag=SECRET-1",
    "reservations/",
    "reports/overdue/",
    "employees/",
    "activity/",
    "webhooks/",
    "webhook-deliveries/",
    "api-keys/",
    "products/",
    "rentals/",
    "rentals/?search=secret",
    "rentals/offers/",
    "customers/",
    "customers/?search=secret",
    "money/entries/",
    "money/cash/changes/",
    "money/payouts/",
    "money/mismatches/",
    "trackers/",
    "zones/",
    "alerts/",
    "racks/",
    "documents/",
    "assistant/conversations/",
]


RECORDS = [
    ("get", "assets/{asset}/"),
    ("patch", "assets/{asset}/"),
    ("get", "assets/{asset}/schedule/"),
    ("get", "assets/by-label/{label}/"),
    ("post", "assets/{asset}/finish-maintenance/"),
    ("patch", "categories/{category}/"),
    ("delete", "categories/{category}/"),
    ("patch", "locations/{place}/"),
    ("delete", "locations/{place}/"),
    ("get", "checkouts/{checkout}/"),
    ("post", "checkouts/{checkout}/return/"),
    ("get", "reservations/{booking}/"),
    ("post", "reservations/{booking}/cancel/"),
    ("get", "employees/BOSS/"),
    ("patch", "employees/BOSS/"),
    ("post", "employees/BOSS/invite/"),
    ("get", "employees/BOSS/summary/"),
    ("get", "webhooks/{endpoint}/"),
    ("patch", "webhooks/{endpoint}/"),
    ("delete", "webhooks/{endpoint}/"),
    ("post", "webhooks/{endpoint}/rotate-secret/"),
    ("get", "webhook-deliveries/{delivery}/"),
    ("post", "webhook-deliveries/{delivery}/retry/"),
    ("delete", "api-keys/{api_key}/"),
    ("get", "products/{product}/"),
    ("patch", "products/{product}/"),
    ("put", "products/{product}/items/"),
    ("get", "rentals/SECRET7/"),
    ("post", "rentals/SECRET7/accept/"),
    ("post", "rentals/SECRET7/hand-over/"),
    ("post", "rentals/SECRET7/cancel/"),
    ("post", "rentals/SECRET7/close/"),
    ("post", "rentals/SECRET7/payments/"),
    ("post", "rentals/SECRET7/payments/{payment}/undo/"),
    ("post", "rentals/SECRET7/refunds/{refund}/done/"),
    ("get", "rentals/SECRET7/extension/"),
    ("post", "rentals/SECRET7/extend/"),
    ("post", "rentals/SECRET7/agreement/"),
    ("get", "rentals/SECRET7/messages/"),
    ("post", "rentals/SECRET7/contacts/"),
    ("get", "customers/{customer}/"),
    ("patch", "customers/{customer}/"),
    ("post", "customers/{customer}/id-check/"),
    ("delete", "customers/{customer}/id-check/"),
    ("get", "customers/{customer}/id-photos/"),
    ("post", "money/mismatches/{mismatch}/solve/"),
    ("get", "trackers/{tracker}/"),
    ("patch", "trackers/{tracker}/"),
    ("post", "trackers/{tracker}/new-key/"),
    ("get", "trackers/{tracker}/track/"),
    ("patch", "zones/{zone}/"),
    ("delete", "zones/{zone}/"),
    ("post", "alerts/{alert}/seen/"),
    ("patch", "racks/{rack}/"),
    ("delete", "racks/{rack}/"),
    ("put", "assets/{asset}/spot/"),
    ("delete", "assets/{asset}/spot/"),
    ("get", "reports/workbooks/{workbook}/"),
    ("get", "documents/{document}/"),
    ("patch", "documents/{document}/"),
    ("delete", "documents/{document}/"),
    ("post", "documents/{document}/uploaded/"),
    ("get", "assistant/conversations/{conversation}/"),
    ("delete", "assistant/conversations/{conversation}/"),
    ("get", "assistant/turns/{turn}/"),
    ("post", "assistant/turns/{turn}/stop/"),
    ("post", "assistant/proposals/{proposal}/accept/"),
    ("post", "assistant/proposals/{proposal}/refuse/"),
]
NO_UUID = "00000000-0000-0000-0000-000000000000"
HAS_A_UUID = {"endpoint", "payment", "refund"}


def api_addresses(patterns, prefix=""):
    for pattern in patterns:
        path = prefix + str(pattern.pattern)
        if hasattr(pattern, "url_patterns"):
            yield from api_addresses(pattern.url_patterns, path)
        elif path.startswith("api/v1/"):
            yield pattern.name


def rows(response):
    body = response.json()
    return body["results"] if isinstance(body, dict) else body


class TestTheApi:
    @pytest.mark.parametrize("path", LISTS)
    def test_lists_show_nothing_from_another_company(self, rival, path):
        ours = api(make_owner())
        theirs = api(rival["owner"])

        assert rows(theirs.get(f"/api/v1/{path}")), "the other company has something to hide"
        found = rows(ours.get(f"/api/v1/{path}"))

        names = {str(value) for row in found for value in row.values()}
        assert not {name for name in names if "secret" in name.lower() or "rival" in name.lower()}

    @pytest.mark.parametrize("path", LISTS)
    def test_the_first_wall_holds_without_the_second(self, rival, path, monkeypatch):
        """The same, with row-level security switched off for every request."""
        real = tenancy._switch_to
        monkeypatch.setattr(tenancy, "_switch_to", lambda scope: real(Scope(all_companies=True)))

        found = rows(api(make_owner()).get(f"/api/v1/{path}"))

        names = {str(value) for row in found for value in row.values()}
        assert not {name for name in names if "secret" in name.lower() or "rival" in name.lower()}

    @pytest.mark.parametrize(("method", "path"), RECORDS)
    def test_ids_from_another_company_do_not_exist(self, rival, method, path):
        path = path.format(
            asset=rival["asset"].pk,
            label=rival["asset"].label_code,
            category=rival["asset"].category_id,
            place=rival["place"].pk,
            checkout=rival["checkout"].pk,
            booking=rival["booking"],
            endpoint=rival["endpoint"].pk,
            delivery=rival["delivery"].pk,
            api_key=rival["api_key"].pk,
            product=rival["product"].pk,
            customer=rival["customer"].pk,
            payment=rival["payment"].pk,
            refund=rival["refund"].pk,
            mismatch=rival["mismatch"].pk,
            tracker=rival["tracker"].pk,
            zone=rival["zone"].pk,
            alert=rival["alert"].pk,
            rack=rival["rack"].pk,
            workbook=rival["workbook"].pk,
            document=rival["document"].pk,
            conversation=rival["turn"].conversation_id,
            turn=rival["turn"].pk,
            proposal=rival["proposal"].pk,
        )
        url = f"/api/v1/{path}"

        assert getattr(api(make_owner()), method)(url, {}).status_code == 404
        # And it's there for its owner, so the test asked for something that exists.
        assert getattr(api(rival["owner"]), method)(url, {}).status_code != 404

    def test_an_items_history_is_empty_for_another_company(self, rival):
        history = f"/api/v1/assets/{rival['asset'].pk}/history/"
        assert rows(api(rival["owner"]).get(history))
        assert rows(api(make_owner()).get(history)) == []

    def test_totals_and_files_leave_other_companies_out(self, rival):
        ours = api(make_owner())
        assert ours.get("/api/v1/board/").json()["items"] == []
        assert ours.get("/api/v1/map/").json() == {"pins": [], "zones": []}
        numbers = ours.get("/api/v1/dashboard/").json()
        assert sum(numbers.pop("assets").values()) == sum(numbers.values()) == 0
        assert b"SECRET" not in ours.get("/api/v1/assets/export/?file_type=csv").content

    def test_every_address_is_covered(self):
        """A new address fails this until it's in a list above, or has a reason here."""
        own_tests = {"asset-history", "board", "dashboard", "asset-export", "search", "map"}
        own_tests |= {"month-report", "use-report", "product-report", "workbook-list"}
        own_tests |= {"late-warnings", "document-search", "gst-report", "gst-file"}
        own_tests |= {"cash-box", "cash-count", "cash-move", "product-not-in-shop", "product-many"}
        only_about_the_caller = {
            "me",
            "company",
            "switch-company",
            "live-ticket",
            "demo-person",
            "asset-import",
            "photo-upload",
            "phone-link",
            "login",
            "change-password",
            "sign-out-everywhere",
            "second-step",
            "confirm-second-step",
            "stop-second-step",
            "send-confirmation",
            "my-shop",
            "rental-quote",
            "money",
            "payment-account",
            "rack-set-up",
            "assistant-ask",
        }
        no_company_yet = {
            "sign-up",
            "sign-in",
            "sign-in-refresh",
            "sign-out",
            "forgot-password",
            "reset-password",
            "confirm-email",
            "demo",
            "invitation-preview",
            "invitation-accept",
            "phone-link-claim",
        }
        # These are for customers. The address says which company, or a secret link does.
        open_to_everyone = {
            "shop",
            "shop-products",
            "shop-product",
            "shop-photo",
            "shop-quote",
            "shop-rent",
            "rental-link",
            "rental-link-pay",
            "rental-link-paid",
            "rental-link-cancel",
            "rental-link-agreement",
            "rental-link-signed",
            "payment-webhook",
            "practice-bank",
        }
        not_about_data = {"health-live", "health-ready", "schema", "docs", "assistant"}
        listed = [path.partition("?")[0] for path in LISTS]
        records = [
            re.sub(r"\{(\w+)\}", lambda one: NO_UUID if one[1] in HAS_A_UUID else "1", path)
            for _, path in RECORDS
        ]

        covered = {resolve(f"/api/v1/{path}").view_name for path in listed + records}

        reasons = own_tests | only_about_the_caller | no_company_yet | not_about_data
        reasons |= open_to_everyone
        assert covered.isdisjoint(reasons)
        assert covered | reasons == set(api_addresses(get_resolver().url_patterns))

    def test_a_tag_from_another_company_cannot_be_checked_out(self, rival):
        make_asset(company=rival["company"], asset_tag="FREE-1")

        response = api(make_member()).post(
            "/api/v1/checkouts/", {"asset_tag": "FREE-1", "due_at": in_days(2).isoformat()}
        )

        assert response.status_code == 404

    def test_two_companies_can_use_the_same_tags_and_codes(self, rival):
        make_asset(asset_tag="SECRET-1")
        make_employee(employee_code="BOSS")

    def test_a_category_from_another_company_cannot_be_used(self, rival):
        make_category(rival["company"], "submarines")
        data = {"asset_tag": "N1", "name": "Sub", "category": "submarines"}
        response = api(make_manager()).post(
            "/api/v1/assets/", data | {"purchase_date": "2026-01-05"}
        )
        assert set(response.json()["errors"]) == {"category"}


class TestTheDatabase:
    """The second wall: PostgreSQL itself, whatever the code asks for."""

    def test_a_query_that_forgets_the_company_still_sees_only_one(self, rival):
        mine = make_asset()
        with for_company(mine.company_id):
            assert list(Asset.objects.all()) == [mine]
            assert Asset.objects.filter(pk=rival["asset"].pk).update(name="Mine now") == 0
            assert CheckOut.objects.count() == 0

    def test_without_a_company_nothing_is_visible(self, rival):
        with tenancy._temporarily(tenancy.NOBODY):
            assert Asset.objects.count() == Employee.objects.count() == Event.objects.count() == 0

    def test_rows_cannot_be_written_for_another_company(self, rival):
        with (
            for_company(make_company("home").pk),
            pytest.raises(Exception, match="row-level security"),
            transaction.atomic(),
        ):
            Location.objects.create(company=rival["company"], name="Planted")

    def test_records_cannot_point_at_another_company(self, rival):
        """Even with both walls down, the keys between tables include the company."""
        with pytest.raises(IntegrityError, match="same_company"), transaction.atomic():
            make_checkout(rival["asset"], make_employee(), returned_at=in_days(0))
            connection.check_constraints()

    @pytest.mark.parametrize("model", PROTECTED, ids=lambda m: m._meta.label)
    def test_every_table_is_protected(self, model):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT relrowsecurity AND relforcerowsecurity,"
                " (SELECT count(*) FROM pg_policy WHERE polrelid = c.oid)"
                " FROM pg_class c WHERE oid = %s::regclass",
                [model._meta.db_table],
            )
            assert cursor.fetchone() == (True, 1), "add protect() to a migration"

    @pytest.mark.parametrize("model", OWNED, ids=lambda m: m._meta.label)
    def test_every_key_between_companies_tables_includes_the_company(self, model):
        with connection.cursor() as cursor:
            for field in model._meta.concrete_fields:
                if isinstance(field, ForeignKey) and issubclass(field.related_model, CompanyOwned):
                    name = f"{model._meta.db_table}_{field.column}_same_company"
                    cursor.execute("SELECT count(*) FROM pg_constraint WHERE conname = %s", [name])
                    assert cursor.fetchone() == (1,), f"add same_company() for {field}"

    def test_every_table_with_a_company_is_covered_by_these_tests(self):
        """Except for the days of the positions. Those have a test in test_tracking.py."""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
                " WHERE a.attname = 'company_id' AND c.relkind IN ('r', 'p')"
                " AND NOT c.relispartition AND c.relnamespace = 'public'::regnamespace"
            )
            assert {row[0] for row in cursor} == {m._meta.db_table for m in PROTECTED}

    def test_a_new_connection_knows_its_company(self):
        mine = make_asset()
        # The test's own transaction can't survive a new connection, so look at the setting.
        with for_company(mine.company_id), connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.company_id', '999999', false)")
            tenancy.on_new_connection(connection)
            cursor.execute("SELECT app_company_id(), app_all_companies()")
            assert cursor.fetchone() == (mine.company_id, False)

    def test_a_role_that_ignores_the_policies_is_refused(self, monkeypatch):
        assert database_role_obeys_row_level_security(["default"]) == []

        class SuperuserCursor:
            __enter__ = lambda self: self  # noqa: E731
            __exit__ = lambda *args: None  # noqa: E731
            execute = lambda *args: None  # noqa: E731
            fetchone = lambda self: ("postgres", True)  # noqa: E731

        with monkeypatch.context() as patched:
            patched.setattr("companies.checks.connection.cursor", SuperuserCursor)
            [error] = database_role_obeys_row_level_security(["default"])
        assert error.id == "companies.E001"


@pytest.mark.django_db(transaction=True)
def test_connections_never_carry_a_company_to_the_next_request():
    """Forty requests for two companies share a few connections."""
    people = [make_member(company=make_company(slug)) for slug in ("one", "two")]
    for person in people:
        make_asset(company=person.company, asset_tag=f"TAG-{person.company.slug}")

    def tags(person):
        return [a["asset_tag"] for a in api(person).get("/api/v1/assets/").json()["results"]]

    results = all_at_once([lambda p=people[n % 2]: (p.company.slug, tags(p)) for n in range(40)])

    assert all(found == [f"TAG-{slug}"] for slug, found in results)


class TestSignUpAndSignIn:
    def sign_up(self, **fields):
        body = {
            "company_name": "Mehta Films",
            "full_name": "Asha Mehta",
            "email": "Asha@Mehta.example",
            "password": PASSWORD,
        }
        return api(None).post("/api/v1/signup/", body | fields)

    def bearer(self, response):
        client = api(None)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")
        return client

    def test_a_new_company_works_right_away(self):
        response = self.sign_up()

        assert response.status_code == 201
        me = self.bearer(response).get("/api/v1/me/").json()
        assert me["company"]["slug"] == "mehta-films"
        assert me["email"] == "asha@mehta.example"
        assert me["role"] == "OWNER"
        assert set(me["permissions"]) == set(Can)
        categories = self.bearer(response).get("/api/v1/categories/").json()
        assert {"Cameras", "Lights", "Audio"} < {one["name"] for one in categories}

    def test_the_same_company_name_gets_another_address(self):
        self.sign_up()
        second = self.sign_up(email="other@example.com")
        assert second.json()["company"]["slug"].startswith("mehta-films-")

    @pytest.mark.parametrize(
        ("fields", "status"),
        [({"password": "12345678"}, 400), ({"email": "nope"}, 400), ({"company_name": ""}, 400)],
    )
    def test_refuses_bad_details(self, fields, status):
        assert self.sign_up(**fields).status_code == status
        assert User.objects.count() == Company.objects.exclude(slug="home").count() == 0

    def test_one_account_per_email(self):
        self.sign_up()
        assert self.sign_up(email="ASHA@mehta.example").json()["code"] == "email_taken"
        assert Company.objects.count() == 1

    def test_someone_in_two_companies_can_switch(self):
        first = make_member(company=make_company("one"))
        make_manager(company=make_company("two"), user=first.user, email=first.email)
        client = api(first)

        assert [c["slug"] for c in client.get("/api/v1/me/").json()["companies"]] == ["one", "two"]
        switched = self.bearer(client.post("/api/v1/auth/switch/", {"company": "two"}))

        me = switched.get("/api/v1/me/").json()
        assert (me["company"]["slug"], me["role"]) == ("two", "MANAGER")
        body = {"email": first.email, "password": PASSWORD, "company": "two"}
        signed_in = api(None).post("/api/v1/auth/token/", body)
        assert signed_in.json()["company"]["slug"] == "two"

    def test_nobody_can_switch_to_a_company_they_are_not_in(self, rival):
        response = api(make_member()).post("/api/v1/auth/switch/", {"company": "rival"})
        assert response.status_code == 403

    def test_wrong_password_and_unknown_email_look_the_same(self):
        member = make_member()
        answers = [
            api(None).post("/api/v1/auth/token/", {"email": email, "password": "wrong-password"})
            for email in (member.email, "nobody@example.com")
        ]
        assert [a.status_code for a in answers] == [401, 401]
        assert answers[0].json() == answers[1].json()

    def test_a_token_stops_working_when_someone_leaves(self):
        member = make_member()
        client = api(member)
        assert client.get("/api/v1/assets/").status_code == 200

        Employee.objects.filter(pk=member.pk).update(is_active=False)

        assert client.get("/api/v1/assets/").status_code == 401

    def test_a_token_without_a_company_is_refused(self):
        from rest_framework_simplejwt.tokens import AccessToken

        client = api(None)
        token = AccessToken.for_user(make_member().user)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        assert client.get("/api/v1/assets/").status_code == 401


class TestSigningInAPhone:
    def claim(self, code):
        return api(None).post("/api/v1/phone-link/claim/", {"code": code})

    def test_a_scanned_code_signs_in_once(self):
        member = make_member()
        code = api(member).post("/api/v1/phone-link/").json()["code"]

        first, second = self.claim(code), self.claim(code)

        phone = APIClient(HTTP_AUTHORIZATION=f"Bearer {first.json()['access']}")
        assert phone.get("/api/v1/me/").json()["email"] == member.email
        assert second.status_code == 410

    @pytest.mark.django_db(transaction=True)
    def test_only_one_of_many_phones_gets_in(self):
        code = api(make_member()).post("/api/v1/phone-link/").json()["code"]
        answers = all_at_once([lambda: self.claim(code)] * 8)
        assert sorted(answer.status_code for answer in answers) == [200] + [410] * 7

    def test_an_old_code_or_someone_who_left_gets_nowhere(self):
        member = make_member()
        old, unused = (api(member).post("/api/v1/phone-link/").json()["code"] for _ in range(2))
        cache.clear()
        assert self.claim(old).status_code == 410

        code = api(member).post("/api/v1/phone-link/").json()["code"]
        Employee.objects.filter(pk=member.pk).update(is_active=False)
        assert self.claim(code).status_code == 410
        assert unused != old


class TestPeople:
    def test_an_invitation_from_start_to_finish(
        self, django_capture_on_commit_callbacks, mailoutbox
    ):
        manager = api(make_manager())
        body = {"full_name": "Rohan Gupta", "email": "rohan@example.com"}
        person = manager.post("/api/v1/employees/", body).json()
        assert person["can_sign_in"] is False
        with django_capture_on_commit_callbacks(execute=True):
            path = f"/api/v1/employees/{person['employee_code']}/invite/"
            assert manager.post(path).status_code == 201

        [email] = mailoutbox
        token = email.body.split("token=")[1].split()[0]
        preview = api(None).post("/api/v1/invitations/preview/", {"token": token}).json()
        assert (preview["company"]["slug"], preview["has_account"]) == ("home", False)
        accept = {"token": token, "password": PASSWORD}
        joined = api(None).post("/api/v1/invitations/accept/", accept)

        assert joined.json()["company"]["slug"] == "home"
        assert api(None).post("/api/v1/invitations/accept/", accept).status_code == 410
        assert manager.post(path).json()["code"] == "already_joined"

    def test_someone_with_an_account_joins_with_their_own_password(self):
        from companies.models import Invitation, digest

        member = make_member(company=make_company("one"))
        place = make_employee(email=member.email)
        Invitation.objects.create(
            company=place.company, employee=place, token_hash=digest("t"), expires_at=in_days(1)
        )
        url = "/api/v1/invitations/accept/"

        assert api(None).post(url, {"token": "t", "password": "not-mine"}).status_code == 401
        assert api(None).post(url, {"token": "t", "password": PASSWORD}).status_code == 200
        place.refresh_from_db()
        assert place.user == member.user

    def test_an_expired_invitation_is_refused(self):
        from companies.models import Invitation, digest

        place = make_employee()
        Invitation.objects.create(
            company=place.company, employee=place, token_hash=digest("t"), expires_at=in_days(-1)
        )
        response = api(None).post("/api/v1/invitations/preview/", {"token": "t"})
        assert response.json()["code"] == "invitation_not_valid"

    def test_only_owners_change_roles(self):
        person, manager, owner = make_member(), make_manager(), make_owner()
        path = f"/api/v1/employees/{person.employee_code}/"

        assert api(manager).patch(path, {"role": "MANAGER"}).json()["code"] == "owners_only"
        assert api(manager).patch(path, {"full_name": "New Name"}).status_code == 200
        assert api(owner).patch(path, {"role": "MANAGER"}).json()["role"] == "MANAGER"

    def test_a_manager_cannot_touch_an_owner(self):
        path = f"/api/v1/employees/{make_owner().employee_code}/"
        response = api(make_manager()).patch(path, {"is_active": False})
        assert response.json()["code"] == "owners_only"

    def test_a_company_keeps_at_least_one_owner(self):
        owner = make_owner()
        path = f"/api/v1/employees/{owner.employee_code}/"
        for change in ({"role": "MEMBER"}, {"is_active": False}):
            assert api(owner).patch(path, change).json()["code"] == "last_owner"

    @pytest.mark.django_db(transaction=True)
    def test_two_owners_cannot_remove_each_other(self):
        for _ in range(5):
            company = make_company(f"duel-{Company.objects.count()}")
            one, two = make_owner(company=company), make_owner(company=company)

            def demote(by, whom):
                return api(by).patch(f"/api/v1/employees/{whom.employee_code}/", {"role": "MEMBER"})

            all_at_once([lambda o=one, t=two: demote(o, t), lambda o=one, t=two: demote(t, o)])
            assert Employee.objects.filter(company=company, role=Role.OWNER).count() == 1


class TestApiKeys:
    def make_key(self, person, **fields):
        response = api(person).post("/api/v1/api-keys/", {"name": "Printer"} | fields)
        return response, self.client(response.json().get("key"))

    def client(self, key):
        client = api(None)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
        return client

    def test_a_key_works_as_its_maker_with_only_what_it_was_given(self):
        owner = make_owner()
        response, program = self.make_key(owner, permissions=["view_reports"])

        assert response.json()["key"].startswith("kr_")
        assert ApiKey.objects.get().key_hash not in response.content.decode()
        assert program.get("/api/v1/me/").json()["permissions"] == ["view_reports"]
        assert program.get("/api/v1/reports/overdue/").status_code == 200
        assert program.post("/api/v1/assets/", {}).status_code == 403
        assert program.post("/api/v1/api-keys/", {"name": "Another"}).status_code == 403

    def test_a_key_stops_working_when_revoked_or_when_its_maker_leaves(self):
        first, second = make_owner(), make_owner()
        response, program = self.make_key(first)
        _, other = self.make_key(second)
        api(second).delete(f"/api/v1/api-keys/{response.json()['id']}/")
        Employee.objects.filter(pk=second.pk).update(is_active=False)

        assert program.get("/api/v1/assets/").status_code == 401
        assert other.get("/api/v1/assets/").status_code == 401

    def test_a_key_cannot_be_turned_into_a_session(self):
        """A session can do everything its owner can. The key can't, so it mustn't get one."""
        owner = create_demo_company()
        key = api(owner).post("/api/v1/api-keys/", {"name": "Read only"}).json()["key"]
        program = APIClient(HTTP_AUTHORIZATION=f"Bearer {key}")
        assert program.get("/api/v1/me/").status_code == 200

        for path, body in [
            ("auth/switch/", {"company": owner.company.slug}),
            ("demo/person/", {"employee_code": owner.employee_code}),
            ("phone-link/", {}),
        ]:
            assert program.post(f"/api/v1/{path}", body).status_code == 403, path

    def test_only_owners_manage_keys(self):
        assert api(make_manager()).get("/api/v1/api-keys/").status_code == 403


def test_webhooks_only_carry_their_own_companys_events(rival):
    company = make_company("home")
    WebhookEndpoint.objects.create(company=company, url="https://home.example/")
    events = [new_event(Event.Type.OVERDUE, c.pk, {}, None) for c in (company, rival["company"])]
    with for_all_companies():
        record(events)

    for event in events:
        assert [d.endpoint.company_id for d in event.deliveries.all()] == [event.company_id]


def test_the_admin_site_shows_every_company_to_staff_only(client, rival):
    make_asset(asset_tag="OURS-1")
    client.force_login(User.objects.create_superuser("staff", "s@example.com", PASSWORD))
    page = client.get("/admin/core/asset/").content.decode()
    assert "OURS-1" in page
    assert "SECRET-1" in page
