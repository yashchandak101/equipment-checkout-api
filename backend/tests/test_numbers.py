"""The reports: what gets used, what comes back late, and what the shop earned."""

import random
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
import urllib3
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from openpyxl import load_workbook
from redis.exceptions import RedisError

from common import storage
from common.breaker import redis_breaker
from companies.models import ApiKey, Company
from companies.tenancy import for_company
from core.models import Asset, CheckOut
from money import books
from money.models import Account
from reports import numbers, services, tasks
from reports.models import Workbook

from .factories import (
    api,
    home,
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
from .test_rentals import (  # noqa: F401
    bring_back,
    hand_over,
    make_product,
    paid_rental,
    practice_money,
    shop,
)

pytestmark = pytest.mark.django_db
INDIA = ZoneInfo("Asia/Kolkata")
NEW_YEAR = datetime(2026, 12, 31, 12, tzinfo=INDIA)


@pytest.fixture
def new_year(monkeypatch):
    """It's noon on the last day of 2026."""
    monkeypatch.setattr(timezone, "now", lambda: NEW_YEAR.astimezone(UTC))


def used(asset, start, end, due=None):
    return make_checkout(
        asset,
        make_employee(),
        checked_out_at=start,
        returned_at=end,
        due_at=due or start + timedelta(days=300),
    )


def an_old_asset(**fields):
    return make_asset(purchase_date=date(2020, 1, 1), **fields)


def share(asset, days):
    table = numbers.use_of_items(home(), numbers.last_days(home(), days))
    return table.set_index("id")["share"][asset.pk]


class TestMonths:
    def test_a_month_starts_when_it_does_where_the_company_is(self, new_year):
        # In London it was still November.
        moment = datetime(2026, 12, 1, 1, tzinfo=INDIA)
        used(make_asset(), moment, moment + timedelta(hours=1))
        [month] = services.month_report(home())["months"]
        assert (month["month"], month["taken"], month["returned"]) == (date(2026, 12, 1), 1, 1)

    def test_months_in_which_nothing_happened_are_there_too(self, new_year):
        for month in (9, 12):
            start = datetime(2026, month, 3, tzinfo=INDIA)
            used(make_asset(), start, start + timedelta(days=2), due=start + timedelta(days=1))
        months = services.month_report(home())["months"]
        assert [month["month"].month for month in months] == [9, 10, 11, 12]
        assert [month["late"] for month in months] == [1, 0, 0, 1]

    def test_goes_back_twelve_months_at_most(self, new_year):
        start = datetime(2024, 1, 1, tzinfo=INDIA)
        used(make_asset(), start, start + timedelta(days=1))
        assert [row["month"] for row in services.month_report(home())["months"]] == [
            date(2026, 12, 1)
        ]

    def test_agrees_with_the_books(self, shop):  # noqa: F811
        rental = paid_rental(make_product())
        hand_over(rental)
        bring_back(rental, days_late=2)
        balance = books.balances(home().pk)
        months = services.month_report(home())["months"]
        assert sum(month["rent"] for month in months) == -balance[Account.RENT] > 0
        assert sum(month["fees"] for month in months) == -balance[Account.FEES]


class TestUse:
    def test_only_counts_the_time_inside_the_period(self, new_year):
        asset = an_old_asset()
        # 10 days began on December 22 at midnight. It was out for three of them.
        used(asset, NEW_YEAR - timedelta(days=100), datetime(2026, 12, 25, tzinfo=INDIA))
        assert share(asset, 10) == pytest.approx(3 / 9.5, abs=0.0001)

    def test_something_that_is_still_out_counts_until_now(self, new_year):
        asset = an_old_asset()
        make_checkout(asset, make_employee(), checked_out_at=datetime(2026, 12, 31, tzinfo=INDIA))
        assert share(asset, 1) == 1
        assert share(asset, 2) == pytest.approx(0.5 / 1.5, abs=0.0001)

    def test_a_new_item_only_counts_since_they_have_it(self, new_year):
        asset = make_asset(purchase_date=date(2026, 12, 30))
        bought = datetime(2026, 12, 30, tzinfo=UTC)
        used(asset, bought, bought + (NEW_YEAR - bought) / 2)
        assert share(asset, 90) == pytest.approx(0.5, abs=0.0001)

    def test_a_category_counts_all_of_its_items(self, new_year):
        busy, idle = an_old_asset(), an_old_asset()
        lens = an_old_asset(category=make_category(home(), "lenses"))
        make_checkout(busy, make_employee(), checked_out_at=NEW_YEAR - timedelta(days=50))
        cameras, lenses = services.use_report(home(), 30)["categories"]
        assert cameras == {"category": "Cameras", "items": 2, "checkouts": 1, "share": 0.5}
        assert lenses == {"category": "Lenses", "items": 1, "checkouts": 0, "share": 0}
        assert idle.category_id != lens.category_id

    def test_finds_what_gathers_dust(self, new_year):
        never, long_ago, recently = (an_old_asset(asset_tag=tag) for tag in ("A", "B", "C"))
        an_old_asset(asset_tag="D")
        make_asset(asset_tag="NEW", purchase_date=NEW_YEAR.date() - timedelta(days=3))
        used(long_ago, NEW_YEAR - timedelta(days=300), NEW_YEAR - timedelta(days=299))
        used(recently, NEW_YEAR - timedelta(days=9), NEW_YEAR - timedelta(days=8))
        report = services.use_report(home(), 90)
        assert [row["asset_tag"] for row in report["unused"]] == ["A", "D", "B"]
        assert report["unused_count"] == 3
        assert report["unused"][0]["last_used"] is None
        assert report["unused"][2]["last_used"] == NEW_YEAR - timedelta(days=299)
        assert [row["asset_tag"] for row in report["busiest"]] == ["C"]
        assert never.asset_tag == "A"

    def test_knows_the_busy_hours(self, new_year):
        # December 28 was a Monday.
        for minute in (5, 55):
            taken = datetime(2026, 12, 28, 9, minute, tzinfo=INDIA)
            used(make_asset(), taken, taken + timedelta(days=1, hours=8))
        assert services.use_report(home(), 30)["hours"] == [
            {"weekday": 1, "hour": 9, "taken": 2, "returned": 0},
            {"weekday": 2, "hour": 17, "taken": 0, "returned": 2},
        ]


class TestProducts:
    def test_rent_adds_up_to_what_is_in_the_books(self, shop):  # noqa: F811
        camera, light = make_product(), make_product("Light", daily_price=300_00)
        for product in (camera, camera, light):
            hand_over(paid_rental(product))
        table = services.product_report(home(), 30)["products"]
        assert [(row["product"], row["rentals"], row["items"]) for row in table] == [
            ("Sony FX3", 2, 2),
            ("Light", 1, 2),
        ]
        assert sum(row["rent"] for row in table) == -books.balances(home().pk)[Account.RENT]

    def test_counts_the_days_on_which_nothing_was_left(self, new_year):
        first, second = make_product(items=2).items.all()
        december = lambda day, hour=12: datetime(2026, 12, day, hour, tzinfo=INDIA)  # noqa: E731
        used(first, december(10), december(14))
        # Colleagues count too: a customer couldn't have had it.
        used(second, december(13), december(13, 18))
        used(second, december(14, 18), december(20))
        [row] = services.product_report(home(), 90)["products"]
        assert row["days_all_out"] == 2  # The 13th and the 14th.

    def test_a_product_that_nobody_wanted_is_there_too(self):
        make_product(items=1)
        [row] = services.product_report(home(), 90)["products"]
        assert (row["rentals"], row["rent"], row["days_all_out"]) == (0, 0, 0)


class TestWhoSeesWhat:
    ADDRESSES = ("months/", "use/", "products/", "workbooks/")

    def test_members_see_none_of_it(self):
        member = api(make_member())
        for address in self.ADDRESSES:
            assert member.get(f"/api/v1/reports/{address}").status_code == 403
        assert member.post("/api/v1/reports/workbooks/", {}).status_code == 403

    def test_a_key_that_may_not_see_payments_sees_no_income(self):
        make_checkout(make_asset(), make_employee())
        owner = make_owner()
        key = api(owner).post(
            "/api/v1/api-keys/", {"name": "Dashboard", "permissions": ["view_reports"]}
        )
        assert ApiKey.objects.count() == 1
        program = api(None)
        program.credentials(HTTP_AUTHORIZATION=f"Bearer {key.json()['key']}")

        def rent_of(client):
            return client.get("/api/v1/reports/months/").json()["months"][0]["rent"]

        assert rent_of(api(owner)) == 0
        assert rent_of(program) is None
        assert program.get("/api/v1/reports/products/").status_code == 403

    def test_nobody_sees_another_companys_numbers(self):
        rival = make_company("rival")
        asset = make_asset(company=rival, purchase_date=date(2020, 1, 1))
        make_checkout(asset, make_employee(company=rival))
        theirs, ours = api(make_manager(company=rival)), api(make_manager())
        theirs.post("/api/v1/reports/workbooks/", {})

        def numbers_for(client):
            months = client.get("/api/v1/reports/months/").json()["months"]
            use = client.get("/api/v1/reports/use/").json()
            files = client.get("/api/v1/reports/workbooks/").json()["results"]
            return sum(m["taken"] for m in months), len(use["busiest"]), len(files)

        assert numbers_for(theirs) == (1, 1, 1)
        assert numbers_for(ours) == (0, 0, 0)

    def test_only_three_periods(self, manager):
        assert manager.get("/api/v1/reports/use/?days=365").status_code == 200
        assert manager.get("/api/v1/reports/use/?days=7").status_code == 400


class TestRemembering:
    def test_the_second_answer_costs_nothing(self, manager, django_assert_max_num_queries):
        first = manager.get("/api/v1/reports/use/").json()
        make_checkout(an_old_asset(), make_employee())
        # Only who is asking.
        with django_assert_max_num_queries(4):
            assert manager.get("/api/v1/reports/use/").json() == first
        cache.clear()
        assert manager.get("/api/v1/reports/use/").json() != first

    def test_works_without_redis(self, manager, monkeypatch):
        make_checkout(an_old_asset(), make_employee())

        def hang(*args):
            raise RedisError

        monkeypatch.setattr(cache, "get_or_set", hang)
        assert len(manager.get("/api/v1/reports/use/").json()["busiest"]) == 1
        assert redis_breaker.is_paused
        assert len(manager.get("/api/v1/reports/use/").json()["busiest"]) == 1


def open_file(workbook):
    return load_workbook(BytesIO(storage.read(workbook.key)))


class TestTheExcelFile:
    def test_from_the_button_to_the_file(self, shop):  # noqa: F811
        product = make_product()
        product.name = "=HYPERLINK(evil)"
        product.save()
        hand_over(paid_rental(product))
        manager = api(make_manager())
        asked = manager.post("/api/v1/reports/workbooks/", {"days": 30})
        assert asked.status_code == 202
        assert (asked.json()["status"], asked.json()["url"]) == ("WAITING", None)

        tasks.write_workbook(asked.json()["id"])

        ready = manager.get(f"/api/v1/reports/workbooks/{asked.json()['id']}/").json()
        assert ready["status"] == "READY"
        answer = urllib3.request("GET", ready["url"])
        assert ready["name"] in answer.headers["Content-Disposition"]
        book = load_workbook(BytesIO(answer.data))
        assert book.sheetnames == [
            "Month by month",
            "Categories",
            "Items",
            "Busy hours",
            "Products",
        ]
        [names, values] = book["Products"].iter_rows(values_only=True)
        assert names == ("Product", "Items", "Rentals", "Rent", "Days with none left")
        # Excel shows the name, and doesn't run it.
        assert values[:4] == ("'=HYPERLINK(evil)", 2, 1, 2000)

    def test_without_income_there_is_none_in_the_file(self):
        make_checkout(make_asset(), make_employee())
        workbook = Workbook.objects.create(company=home(), days=30, has_income=False)
        services.write(workbook)
        book = open_file(workbook)
        assert "Products" not in book.sheetnames
        assert "Rent" not in [cell.value for cell in book["Month by month"][1]]

    def test_an_empty_company_gets_a_file_too(self):
        workbook = Workbook.objects.create(company=home(), days=365, has_income=True)
        services.write(workbook)
        assert open_file(workbook)["Items"].max_row == 1

    def test_says_so_when_it_does_not_work(self, manager, monkeypatch):
        asked = manager.post("/api/v1/reports/workbooks/", {}).json()
        monkeypatch.setattr(services.storage, "write", lambda *args: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            tasks.write_workbook(asked["id"])
        [file] = manager.get("/api/v1/reports/workbooks/").json()["results"]
        assert (file["status"], file["url"]) == ("FAILED", None)

    def test_one_that_was_forgotten_gets_written(self, monkeypatch):
        written = []
        monkeypatch.setattr(tasks.write_workbook, "delay", written.append)
        for minutes in (0, 5):
            created_at = timezone.now() - timedelta(minutes=minutes)
            last = Workbook.objects.create(
                company=home(), days=30, has_income=True, created_at=created_at
            )
        tasks.write_missed_workbooks()
        assert written == [str(last.pk)]

    def test_old_ones_go_away_with_their_files(self):
        def make(days_ago, **period):
            workbook = Workbook.objects.create(
                company=home(), has_income=True, created_at=in_days(-days_ago), **period
            )
            services.write(workbook)
            return workbook

        old, new = make(8, days=30), make(1, days=30)
        month = make(300, month=date(2026, 1, 1))
        tasks.forget_old_workbooks()
        assert set(Workbook.objects.all()) == {new, month}
        assert storage.read(old.key) is None
        assert storage.read(new.key) is not None


class TestEveryMonth:
    @pytest.fixture
    def company(self):
        company = home()
        company.monthly_report = True
        company.save()
        return company

    @pytest.fixture
    def at(self, monkeypatch):
        def set_clock(day, hour):
            moment = datetime(2027, 1, day, hour, 20, tzinfo=INDIA).astimezone(UTC)
            monkeypatch.setattr(timezone, "now", lambda: moment)
            tasks.send_monthly_reports()
            return len(mail.outbox)

        return set_clock

    def test_managers_hear_about_the_last_month_once(self, company, at):
        make_manager(full_name="Meera"), make_owner(), make_member()
        make_employee(role="MANAGER")  # Has no account.
        start = datetime(2026, 12, 5, tzinfo=INDIA)
        used(make_asset(), start, start + timedelta(days=9), due=start + timedelta(days=1))
        used(make_asset(), start, start + timedelta(days=1))

        assert at(day=1, hour=6) == 0
        assert at(day=1, hour=7) == 2
        assert at(day=1, hour=8) == 2
        assert at(day=2, hour=7) == 2

        message = mail.outbox[0]
        assert message.subject == "Home in December"
        assert "In December, 2 items were taken, and 1 came back late." in message.body
        [workbook] = Workbook.objects.all()
        assert (workbook.month, workbook.status) == (date(2026, 12, 1), "READY")
        assert workbook.name == "Kitroom December 2026.xlsx"

    def test_the_first_of_the_month_comes_later_in_london(self, company, at):
        make_owner()
        company.timezone = "Europe/London"
        company.save()
        assert at(day=1, hour=8) == 0
        assert at(day=1, hour=13) == 1

    def test_only_for_companies_that_want_it(self, company, at):
        make_owner(), make_owner(company=make_company("quiet"))
        assert at(day=1, hour=7) == 1

    def test_never_from_a_demo(self, company, at):
        """Anyone can open one, and enter any email address."""
        make_owner()
        Company.objects.update(erase_after=datetime(2027, 2, 1, tzinfo=UTC))
        assert at(day=1, hour=7) == 0

    def test_one_company_with_a_problem_does_not_stop_the_others(self, company, at, monkeypatch):
        make_owner()
        broken = make_company("a-broken-one")
        broken.monthly_report = True
        broken.save()
        real = services.write
        monkeypatch.setattr(
            services, "write", lambda w: 1 / 0 if w.company_id == broken.pk else real(w)
        )
        assert at(day=1, hour=7) == 1

    def test_everyone_who_sees_reports_can_open_it(self, company):
        with for_company(company.pk):
            Workbook.objects.create(company=company, month=date(2026, 12, 1), has_income=True)
        [file] = api(make_manager()).get("/api/v1/reports/workbooks/").json()["results"]
        assert file["month"] == "2026-12-01"

    def test_managers_switch_it_on_in_the_settings(self):
        answer = api(make_owner()).patch("/api/v1/company/", {"monthly_report": True})
        assert answer.json()["monthly_report"] is True
        assert api(make_manager()).patch("/api/v1/company/", {}).status_code == 403


@pytest.mark.parametrize("seed", range(5))
def test_agrees_with_counting_by_hand(new_year, seed):
    dice = random.Random(seed)  # noqa: S311
    items = list(make_product(items=2).items.all())
    Asset.objects.update(purchase_date=date(2020, 1, 1))
    trips = {item: [] for item in items}
    for item in items:
        end = NEW_YEAR - timedelta(days=40)
        while (start := end + timedelta(minutes=dice.randint(1, 5000))) < NEW_YEAR:
            end = start + timedelta(minutes=dice.randint(1, 5000))
            trips[item].append((start, min(end, NEW_YEAR)))
            used(item, *trips[item][-1])

    def hours_away(item, start, end):
        return sum(max(0, (min(b, end) - max(a, start)).total_seconds()) for a, b in trips[item])

    nights = [datetime(2026, 12, day, tzinfo=INDIA) for day in range(2, 32)]
    days = [(night, min(night + timedelta(days=1), NEW_YEAR)) for night in nights]
    [product] = services.product_report(home(), 30)["products"]
    assert product["days_all_out"] == sum(
        all(hours_away(item, *day) for item in items) for day in days
    )
    whole_time = (NEW_YEAR - nights[0]).total_seconds()
    for row in services.use_report(home(), 30)["busiest"]:
        [item] = [item for item in items if item.pk == row["id"]]
        share = hours_away(item, nights[0], NEW_YEAR) / whole_time
        assert row["share"] == pytest.approx(share, abs=0.0001)


def test_a_check_out_counts_once_in_every_report(new_year):
    """The three reports count the same thing in different ways."""
    for number in range(1, 40):
        start = NEW_YEAR - timedelta(days=number * 2, hours=number * 7)
        used(an_old_asset(), start, start + timedelta(days=number % 5, hours=1))
    report = services.use_report(home(), 90)
    months = services.month_report(home())["months"]
    count = CheckOut.objects.count()
    assert sum(row["checkouts"] for row in report["categories"]) == count
    assert sum(row["taken"] for row in report["hours"]) == count
    assert sum(row["taken"] for row in months) == count
