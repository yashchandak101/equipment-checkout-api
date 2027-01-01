"""A month of GST: two cameras, a drone and a crane, in December 2026."""

from datetime import date, datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook

from common import clock
from money.models import Provider
from rentals import services
from rentals.models import Rental, shop_of
from rentals.prices import bill_of
from reports.gst import minus, month_of, part_of, tables_of

from .factories import api, home, make_company, make_manager, make_member
from .test_rentals import make_product

INDIA = ZoneInfo("Asia/Kolkata")
COMPANY = {"full_name": "Nila Films", "state": "MH", "gstin": "27ABCDE1234F1Z5"}
NEIGHBOR = {"full_name": "Kabir Shah", "state": "MP"}
FROM_PUNE = {"full_name": "Tara Pillai", "state": "MH"}


def at(month, day, hour=12, minute=0):
    year = 2027 if month == 1 else 2026
    return datetime(year, month, day, hour, minute, tzinfo=INDIA)


class Desk:
    """The people at the counter, on another day."""

    def __init__(self):
        self.shop = shop_of(home())
        self.shop.gstin = "23ABCDE1234F1Z5"
        self.shop.save()
        self.manager = make_manager()
        self.phone = 9826000000
        make_product("Camera", items=4, deposit=5000_00)
        make_product("Drone", items=2, daily_price=2000_00, deposit=0, gst_percent=5)
        make_product("Crane", items=1, daily_price=1_00_000_00, deposit=0)

    def rent(self, moment, customer, *products, first, last=None, pays=0):
        self.phone += 1
        with clock.pretending(moment):
            rental = services.rent_at_counter(
                self.shop,
                wanted=dict.fromkeys(products, 1),
                first_day=first.date(),
                last_day=(last or first).date(),
                customer={"email": "", "phone": str(self.phone), "address": "", "gstin": ""}
                | customer,
                actor=self.manager,
                request_key=f"desk-{self.phone}",
            )
            if pays == "all":
                pays = rental.total
            if pays:
                self.take(rental, pays)
        return rental

    def take(self, rental, amount):
        services.take_payment(rental.pk, amount=amount, provider=Provider.CASH, actor=self.manager)

    def hand_over(self, moment, rental):
        tags = rental.reservations.active().values_list("asset__asset_tag", flat=True)
        with clock.pretending(moment):
            services.hand_over(rental.pk, list(tags), actor=self.manager, pays_later=True)


@pytest.fixture
def desk():
    return Desk()


@pytest.fixture
def december(desk):
    early = desk.rent(at(11, 28), NEIGHBOR, "camera", first=at(12, 2), last=at(12, 3), pays="all")
    desk.hand_over(at(12, 2), early)
    for moment, customer, products in [
        (at(12, 10), COMPANY, ["camera", "drone"]),
        (at(12, 15), FROM_PUNE, ["crane"]),
        (at(12, 20), FROM_PUNE, ["camera"]),
    ]:
        rental = desk.rent(moment, customer, *products, first=moment, pays="all")
        desk.hand_over(moment, rental)
    # On New Year's Eve, one customer pays a part of what they'll pick up next week. And half an
    # hour after midnight, another one gets something. In London, that's still December.
    desk.rent(at(12, 31, 18), NEIGHBOR, "drone", first=at(1, 5), pays=500_00)
    late = desk.rent(at(12, 31, 18), NEIGHBOR, "camera", first=at(1, 1))
    desk.hand_over(at(1, 1, 0, 30), late)
    return month_of(home(), date(2026, 12, 1))


def rows(month, sheet):
    """Without the empty columns, and the ones that are always the same."""
    table = tables_of(month)[sheet]
    return [
        [value for value in row if value not in ("", "N", "OE", "Regular B2B", "NA", 0)]
        for row in table.rows
    ]


@pytest.mark.django_db
class TestTheTables:
    def test_companies_are_listed_invoice_by_invoice(self, december):
        who = ["27ABCDE1234F1Z5", "Nila Films", "26-27/0002", "10-Dec-2026", 3280.0]
        assert rows(december, "b2b,sez,de") == [
            [*who, "27-Maharashtra", 18, 1000.0],
            [*who, "27-Maharashtra", 5, 2000.0],
        ]

    def test_everyone_else_is_one_sum_for_each_state(self, december):
        assert rows(december, "b2cs") == [
            ["23-Madhya Pradesh", 18, 2000.0],
            ["27-Maharashtra", 18, 1000.0],
        ]

    def test_except_for_more_than_a_lakh_to_another_state(self, december):
        assert rows(december, "b2cl") == [
            ["26-27/0003", "15-Dec-2026", 118000.0, "27-Maharashtra", 18, 100000.0]
        ]

    def test_one_row_for_each_rate_with_the_code(self, december):
        code = ["9973", "Leasing or rental services without operator"]
        assert rows(december, "hsn(b2b)") == [
            [*code, 1180.0, 18, 1000.0, 180.0],
            [*code, 2100.0, 5, 2000.0, 100.0],
        ]
        # IGST for the crane and one camera, and both halves for the other camera.
        assert rows(december, "hsn(b2c)") == [
            [*code, 121540.0, 18, 103000.0, 18180.0, 180.0, 180.0]
        ]

    def test_all_numbers_of_the_month_without_a_gap(self, december):
        assert rows(december, "docs") == [
            ["Invoices for outward supply", "26-27/0001", "26-27/0004", 4]
        ]
        january = month_of(home(), date(2027, 1, 1))
        assert rows(january, "docs") == [
            ["Invoices for outward supply", "26-27/0005", "26-27/0005", 1]
        ]

    def test_money_that_came_early_counts_when_it_comes(self, december):
        november = month_of(home(), date(2026, 11, 1))
        # ₹7,360 came in, but ₹5,000 of it is the deposit, and ₹360 is the tax.
        assert rows(november, "at") == [["23-Madhya Pradesh", 18, 2000.0]]
        assert rows(november, "docs") == []
        # In December there's an invoice, so the tax from November is taken back.
        assert rows(december, "atadj") == [["23-Madhya Pradesh", 18, 2000.0]]
        # And ₹500 came in for January, with 5% in it.
        assert rows(december, "at") == [["23-Madhya Pradesh", 5, 476.19]]

    def test_everything_together(self, december):
        assert december.sold().amount == 106_000_00
        declared = december.to_declare
        assert declared.amount == 106_000_00 - 2000_00 + 476_19
        assert declared.gst.igst == 180_00 + 100_00 + 18_000_00 + 180_00
        # The camera of ₹360 was declared in November already.
        assert declared.gst.cgst + declared.gst.sgst == 360_00 - 360_00 + 23_81


@pytest.mark.django_db
class TestSpecialCases:
    def test_who_cancels_in_time_gets_the_tax_back_too(self, desk):
        rental = desk.rent(at(11, 28), NEIGHBOR, "camera", first=at(12, 20), pays="all")
        with clock.pretending(at(12, 1)):
            services.cancel(rental.pk, actor=desk.manager)
        december = month_of(home(), date(2026, 12, 1))
        assert rows(december, "atadj") == [["23-Madhya Pradesh", 18, 1000.0]]
        assert december.numbers == []
        assert december.to_declare.amount == -1000_00

    def test_keeping_it_for_longer_changes_nothing_about_the_past(self, desk):
        """They had paid ₹1,180 and the deposit. The second day is from after that."""
        rental = desk.rent(at(11, 28), NEIGHBOR, "camera", first=at(12, 1), pays="all")
        desk.hand_over(at(12, 1), rental)
        with clock.pretending(at(12, 1, 15)):
            services.extend(rental.pk, date(2026, 12, 2), actor=desk.manager)
        november = month_of(home(), date(2026, 11, 1))
        assert rows(november, "at") == [["23-Madhya Pradesh", 18, 1000.0]]

    def test_a_shop_without_a_number_has_nothing_to_tell(self, desk):
        desk.shop.gstin = ""
        desk.shop.save()
        rental = desk.rent(at(12, 5), NEIGHBOR, "camera", first=at(12, 5), pays="all")
        desk.hand_over(at(12, 5), rental)
        later = desk.rent(at(12, 5), NEIGHBOR, "camera", first=at(1, 5), pays="all")
        assert later.tax == 0
        december = month_of(home(), date(2026, 12, 1))
        assert (december.numbers, december.sales, december.advances) == ([], [], [])

    def test_what_has_no_gst_is_in_a_table_of_its_own(self, desk):
        make_product("Books", items=1, daily_price=100_00, deposit=0, gst_percent=0)
        rental = desk.rent(at(12, 5), NEIGHBOR, "books", first=at(12, 5), pays="all")
        desk.hand_over(at(12, 5), rental)
        december = month_of(home(), date(2026, 12, 1))
        assert rows(december, "b2cs") == []
        assert ["Intra-State supplies to unregistered persons", 100.0] in rows(december, "exemp")
        assert len(rows(december, "docs")) == 1

    def test_an_invoice_for_nothing_still_has_a_number(self, desk):
        rental = desk.rent(at(12, 5), NEIGHBOR, "camera", first=at(12, 5))
        Rental.objects.filter(pk=rental.pk).update(
            rent=0, discount=1000_00, cgst=0, sgst=0, taxes=[]
        )
        desk.hand_over(at(12, 5), rental)
        december = month_of(home(), date(2026, 12, 1))
        assert rows(december, "docs") == [
            ["Invoices for outward supply", "26-27/0001", "26-27/0001", 1]
        ]
        assert december.sales == []

    def test_a_part_payment_is_split_between_the_rates(self):
        """₹1,000 of camera and ₹2,000 of drone are ₹1,180 and ₹2,100 with the tax."""
        agreed = bill_of([(18, 1000_00), (5, 2000_00)], is_same_state=True)
        half = part_of(agreed, 1640_00)
        assert [(part.percent, part.amount) for part in half.parts] == [(18, 500_00), (5, 1000_00)]
        assert half.total == 1640_00
        # More than the rent is for the deposit.
        assert part_of(agreed, 9999_00).amount == 3000_00
        assert minus(agreed, half).amount == 1500_00
        assert minus(half, agreed).parts == ()


@pytest.mark.django_db
class TestTheApi:
    URL = "/api/v1/reports/gst/"

    def test_the_numbers_for_the_page(self, december):
        answer = api(make_manager()).get(f"{self.URL}?month=2026-12").json()
        assert (answer["first_month"], answer["invoices"]) == ("2026-12-01", 4)
        assert answer["to_companies"] == {
            "amount": 3000_00,
            "cgst": 0,
            "sgst": 0,
            "igst": 280_00,
        }
        assert answer["used_up"]["amount"] == 2000_00
        assert answer["to_declare"]["amount"] == 104_476_19

    def test_the_file(self, december):
        answer = api(make_manager()).get(f"{self.URL}file/?month=2026-12")
        assert 'filename="GST December 2026.xlsx"' in answer.headers["Content-Disposition"]
        book = load_workbook(BytesIO(answer.content))
        assert book.sheetnames == [
            "Overview",
            "b2b,sez,de",
            "b2cl",
            "b2cs",
            "at",
            "atadj",
            "exemp",
            "hsn(b2b)",
            "hsn(b2c)",
            "docs",
            "All invoices",
            "Paid ahead",
        ]
        overview = {row[0].value: [cell.value for cell in row[1:]] for row in book["Overview"]}
        assert overview["4 invoices"] == [106_000.0, 18_460.0, 180.0, 180.0]
        assert overview["Together"][0] == 104_476.19
        everything = list(book["All invoices"].values)
        assert len(everything) == 1 + 5
        # Two rates on one invoice, and its total is only there once.
        assert [row[-1] for row in everything[1:]] == [2360, 3280, None, 118_000, 1180]

    def test_a_name_cannot_be_a_formula(self, desk):
        name = {"full_name": '=HYPERLINK("https://evil.example", "Click")'}
        rental = desk.rent(at(12, 5), COMPANY | name, "camera", first=at(12, 5), pays="all")
        desk.hand_over(at(12, 5), rental)
        answer = api(make_manager()).get(f"{self.URL}file/?month=2026-12")
        book = load_workbook(BytesIO(answer.content))
        assert book["b2b,sez,de"]["B2"].value.startswith("'=")

    def test_a_month_without_anything(self, desk):
        answer = api(make_manager()).get(f"{self.URL}?month=2026-10").json()
        assert (answer["first_month"], answer["invoices"]) == (None, 0)
        file = api(make_manager()).get(f"{self.URL}file/?month=2026-10")
        assert file.status_code == 200

    @pytest.mark.parametrize("month", ["", "2026", "2026-13", "2026-1", "12-2026"])
    def test_only_real_months(self, desk, month):
        assert api(make_manager()).get(f"{self.URL}?month={month}").status_code == 400

    def test_only_for_people_who_see_payments_and_only_their_own(self, december):
        for path in (self.URL, f"{self.URL}file/"):
            assert api(make_member()).get(f"{path}?month=2026-12").status_code == 403
        rival = api(make_manager(company=make_company("rival")))
        assert rival.get(f"{self.URL}?month=2026-12").json()["invoices"] == 0

    def test_a_busy_month_takes_no_more_questions(self, december, django_assert_max_num_queries):
        with django_assert_max_num_queries(6):
            month_of(home(), date(2026, 12, 1))
