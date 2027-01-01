from datetime import date
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import openpyxl
import pandas as pd
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from core.models import Asset, Category, Location
from events.models import Event
from rentals.models import Product
from spreadsheets import reading

from .factories import (
    api,
    home,
    make_asset,
    make_category,
    make_checkout,
    make_company,
    make_employee,
    make_member,
    make_owner,
)

pytestmark = pytest.mark.django_db

URL = "/api/v1/assets/import/"
HEADINGS = "Asset tag,Name,Category,Purchase date,Location,Serial number"


def upload(client, content, name="equipment.csv"):
    content = content if isinstance(content, bytes) else content.encode()
    return client.post(URL, {"file": SimpleUploadedFile(name, content)}, format="multipart")


def csv(*rows):
    return "\n".join([HEADINGS, *rows])


def test_adds_everything_including_new_categories_and_locations(manager):
    response = upload(
        manager,
        csv(
            "007,Sony FX3,Cameras,2026-01-05,Main studio,SN1",
            "008,Boom pole,Audio gear,2026-02-01,,",
        ),
    )

    assert response.status_code == 201
    assert response.json() == {
        "added": 2,
        "products": 0,
        "without_price": ["Sony FX3", "Boom pole"],
        "new_tags": 0,
        "categories": ["Cameras", "Audio gear"],
        "not_used": [],
    }
    first, second = Asset.objects.order_by("asset_tag")
    assert (first.asset_tag, first.category.slug, first.location.name) == (
        "007",
        "cameras",
        "Main studio",
    )
    assert (second.category.slug, second.location) == ("audio-gear", None)
    assert Event.objects.get().data == {"assets": 2}


def test_reads_excel_files_too(manager):
    out = BytesIO()
    row = {"asset_tag": "X-1", "name": "Tripod", "category": "Cameras"}
    pd.DataFrame([row | {"purchase_date": "2026-03-01"}]).to_excel(out, index=False)

    assert upload(manager, out.getvalue(), "equipment.xlsx").json()["added"] == 1


def test_every_problem_is_reported_and_nothing_is_saved(manager):
    make_asset(asset_tag="TAKEN")
    make_asset(company=make_company("other"), asset_tag="OTHERS")
    response = upload(
        manager,
        csv(
            "TAKEN,Camera,Cameras,2026-01-05,,",
            "NEW,,Cameras,2026-01-05,,",
            "DATE,Camera,Cameras,31/02/2026,,",
            "TWICE,Camera,Cameras,2026-01-05,,",
            "TWICE,Camera,Cameras,2026-01-05,,",
            f"{'L' * 33},Camera,Cameras,2026-01-05,,",
            "OTHERS,Camera,Cameras,2026-01-05,,",
        ),
    )

    assert response.status_code == 400
    found = [(p["row"], p["column"]) for p in response.json()["problems"]]
    assert found == [
        (2, "asset_tag"),
        (3, "name"),
        (4, "purchase_date"),
        (6, "asset_tag"),
        (7, "asset_tag"),
    ]
    assert Asset.objects.filter(company=home()).count() == 1
    assert not Category.objects.filter(slug="audio-gear").exists()
    assert Location.objects.count() == 0


@pytest.mark.parametrize(
    ("content", "name"),
    [
        (b"\x00\x01 not a sheet", "x.xlsx"),
        (b"", "x.csv"),
        (b"a,b\n1,2", "x.csv"),
        (b"Sony FX3,2\nCanon C70,1", "x.csv"),
        (b"\xff\xfe\xff", "x.csv"),
        (csv(*["T,N,C,2026-01-01,,"] * 5001).encode(), "x.csv"),
        ("\n".join(["Name,Qty", *["C-stand,500"] * 11]).encode(), "x.csv"),
    ],
)
def test_refuses_files_it_cannot_use(manager, content, name):
    response = upload(manager, content, name)
    assert response.status_code == 400
    assert Asset.objects.count() == 0


def test_an_export_can_be_imported_again_and_never_runs_formulas(manager):
    make_asset(asset_tag="A-1", name='=HYPERLINK("https://evil.example")')
    make_asset(company=make_company("other"), asset_tag="OTHERS")

    file = manager.get("/api/v1/assets/export/")

    sheet = openpyxl.load_workbook(BytesIO(file.content)).active
    rows = list(sheet.iter_rows(values_only=True))
    assert [row[0] for row in rows] == ["asset_tag", "A-1"]
    assert sheet["B2"].data_type == "s"
    assert sheet["B2"].value.startswith("'=")
    text = manager.get("/api/v1/assets/export/?file_type=csv").content.decode()
    assert text.splitlines()[0].startswith("asset_tag,name,category,purchase_date")
    Asset.objects.all().delete()
    again = upload(manager, file.content, "equipment.xlsx").json()
    assert (again["added"], again["not_used"]) == (1, ["status"])


def test_members_cannot_import_or_export():
    member = api(make_member())
    assert upload(member, csv()).status_code == 403
    assert member.get("/api/v1/assets/export/").status_code == 403


def test_the_dashboard_counts_what_each_person_may_see(manager):
    from .factories import in_days, make_checkout

    member = make_member()
    make_checkout(make_asset(), member, due_at=in_days(0.5))
    make_checkout(make_asset(), make_member(), due_at=in_days(-1), checked_out_at=in_days(-3))
    make_asset(status=Asset.Status.MAINTENANCE)
    make_asset(company=make_company("other"))

    everything = manager.get("/api/v1/dashboard/").json()
    own = api(member).get("/api/v1/dashboard/").json()

    assert everything["assets"] == {"AVAILABLE": 0, "CHECKED_OUT": 2, "MAINTENANCE": 1}
    assert (everything["checked_out"], everything["overdue"], everything["due_today"]) == (2, 1, 1)
    assert (own["checked_out"], own["overdue"], own["due_today"]) == (1, 0, 1)


def test_the_board_shows_every_item_and_who_has_it():
    mine, theirs, free = make_asset(), make_asset(), make_asset()
    member = make_member()
    checkout = make_checkout(mine, member)
    make_checkout(theirs, make_employee(full_name="Someone Else"))
    make_asset(company=make_company("other"))

    board = api(member).get("/api/v1/board/").json()

    assert board["total"] == 3
    assert [category["slug"] for category in board["categories"]] == ["cameras"]
    assert {item["id"]: (item["is_mine"], item["holder"]) for item in board["items"]} == {
        mine.pk: (True, member.full_name),
        theirs.pk: (False, "Someone Else"),
        free.pk: (False, None),
    }
    assert all(item["due_at"] for item in board["items"] if item["id"] != free.pk)
    assert checkout.pk in {item["checkout_id"] for item in board["items"]}


@pytest.mark.parametrize(
    ("name", "shape"),
    [
        ("Drones", "drone"),
        ("Camera lenses", "lens"),
        ("Sound", "microphone"),
        ("Cars and vans", "vehicle"),
        ("Memory cards", "case"),
    ],
)
def test_a_new_category_gets_a_shape_that_suits_its_name(manager, name, shape):
    assert manager.post("/api/v1/categories/", {"name": name}).json()["shape"] == shape


# --- The lists that shops have already ------------------------------------------------------


def excel(*rows) -> bytes:
    """Like someone typed it: numbers are numbers, and dates are dates."""
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


A_REAL_LIST = excel(
    ["Northlight Studios, 14 Vijay Nagar, Indore"],
    ["Rate list from 1 January 2027"],
    [],
    ["S.No.", "Item", "Qty", "Rent / Day (₹)", "Security Deposit", "GST", "Remarks"],
    [None, "CAMERAS"],
    [1, "Sony FX3", 2, 3500, 30000, 0.18, "with cage"],
    [2, "Canon C70", 1, "Rs. 5,500/-", 45000, 0.18],
    [None, "LIGHTS"],
    [3, "Aputure 600d", 3, 1500, None, 0.18],
    [4, "C-stand", 12, 100, None, "18%"],
    [None, "DRONES"],
    [5, "Mavic 4", 1, 3000, 30000, "5%"],
    [6, "Spare propellers", 4, "-", None, None, "ask Raju"],
    [None, "TOTAL", 23],
)


def test_understands_the_price_list_of_a_shop(manager):
    answer = upload(manager, A_REAL_LIST, "list.xlsx")

    assert answer.status_code == 201, answer.json()
    assert answer.json() == {
        "added": 23,
        "products": 5,
        "without_price": ["Spare propellers"],
        "new_tags": 23,
        "categories": ["Cameras", "Lights", "Drones"],
        "not_used": ["S.No.", "Remarks"],
    }
    fx3, mavic = (Product.objects.get(name=name) for name in ("Sony FX3", "Mavic 4"))
    assert (fx3.daily_price, fx3.deposit, fx3.gst_percent) == (3500_00, 30000_00, 18)
    assert (mavic.category.slug, mavic.gst_percent, mavic.is_published) == ("drones", 5, True)
    assert [item.asset_tag for item in fx3.items.all()] == ["CAM-001", "CAM-002"]
    assert Product.objects.get(name="C-stand").items.count() == 12
    spare = Asset.objects.filter(name="Spare propellers")
    assert [item.asset_tag for item in spare] == ["DRO-002", "DRO-003", "DRO-004", "DRO-005"]
    assert {item.product for item in spare} == {None}
    assert spare[0].purchase_date is None


def test_a_check_says_the_same_and_saves_nothing(manager):
    file = {"file": SimpleUploadedFile("list.xlsx", A_REAL_LIST), "only_check": "true"}
    check = manager.post(URL, file, format="multipart")
    assert check.status_code == 200
    assert not Asset.objects.exists()
    assert not Product.objects.exists()
    assert not Category.objects.filter(slug="drones").exists()
    assert not Event.objects.exists()
    assert upload(manager, A_REAL_LIST, "list.xlsx").json() == check.json()


def test_every_problem_in_a_price_list_has_its_row(manager):
    answer = upload(
        manager,
        excel(
            ["Item", "Qty", "Price per day", "Deposit", "Serial no"],
            ["Sony FX3", "two", 3500],
            ["Sony FX3", 1, "call us"],
            ["Canon C70", 1, 5500],
            ["canon c70", 1, 6000],
            ["Boom pole", 1, None, 500],
            ["Ring light", 2, 250, None, "SN-9"],
            ["Tube light", 501, 250],
        ),
        "list.xlsx",
    )
    assert answer.status_code == 400
    assert [(p["row"], p["column"]) for p in answer.json()["problems"]] == [
        (2, "quantity"),
        (3, "price_per_day"),
        (5, "price_per_day"),
        (6, "price_per_day"),
        (7, "serial_number"),
        (8, "quantity"),
    ]
    assert not Asset.objects.exists()


def test_one_more_of_the_same_joins_what_the_shop_has(manager):
    upload(manager, excel(["Name", "Category", "Rent"], ["Sony FX3", "Cameras", 3500]), "a.xlsx")
    more = excel(["Name", "Category", "Rent"], ["sony fx3 ", "cameras", 3500])
    answer = upload(manager, more, "b.xlsx")
    assert answer.status_code == 201, answer.json()
    fx3 = Product.objects.get()
    assert (fx3.name, fx3.items.count(), fx3.deposit) == ("Sony FX3", 2, 0)
    assert Category.objects.filter(name__iexact="cameras").count() == 1


def test_a_list_never_changes_a_price_that_customers_see(manager):
    upload(manager, excel(["Name", "Rent"], ["Sony FX3", 3500]), "a.xlsx")
    answer = upload(manager, excel(["Name", "Rent"], ["Sony FX3", 3600]), "b.xlsx")
    [problem] = answer.json()["problems"]
    assert (problem["row"], problem["column"]) == (2, "price_per_day")
    assert Product.objects.get().daily_price == 3500_00


def test_new_tags_go_on_after_the_highest_one(manager):
    make_asset(asset_tag="CAM-041", category=make_category(home(), "cameras"))
    make_asset(company=make_company("other"), asset_tag="CAM-900")
    file = excel(
        ["Tag", "Name", "Category"],
        ["CAM-050", "Sony FX3", "Cameras"],
        [None, "Canon C70", "Cameras"],
        [None, "Bag", "Camera bags"],
        [None, "Stand", "ट्राइपॉड"],
    )
    assert upload(manager, file, "list.xlsx").json()["new_tags"] == 3
    tags = dict(Asset.objects.filter(company=home()).values_list("name", "asset_tag"))
    assert tags["Canon C70"] == "CAM-051"
    assert tags["Bag"] == "CAM-052", "two categories can start with the same letters"
    assert tags["Stand"] == "KIT-001", "and some have no letters that fit on a label"


def test_a_brand_in_its_own_column_belongs_to_the_name(manager):
    file = excel(
        ["Type", "Make", "Model"], ["Cameras", "Sony", "FX3"], [None, "Sony", "Sony A7 IV"]
    )
    upload(manager, file, "list.xlsx")
    names = Asset.objects.values_list("name", "category__name")
    assert set(names) == {("Sony FX3", "Cameras"), ("Sony A7 IV", "Cameras")}


def test_empty_rows_do_not_count(manager):
    """People color whole sheets, down to the last row."""
    file = excel(["Name"], ["Sony FX3"], *[[]] * 6000, ["Canon C70"])
    assert upload(manager, file, "list.xlsx").json()["added"] == 2


def test_a_tiny_file_that_unpacks_to_a_huge_one_is_refused(manager):
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as packed:
        packed.writestr("xl/sharedStrings.xml", b" " * (reading.MOST_UNPACKED + 1))
    assert len(out.getvalue()) < 200_000
    answer = upload(manager, out.getvalue(), "list.xlsx")
    assert (answer.status_code, answer.json()["code"]) == (400, "file_not_readable")


def test_a_csv_from_an_old_excel_works_too(manager):
    content = "Name;Qty;Place\nRøde mic;2;Shelf 1\n;;\nBoom pole;;\n".encode("cp1252")
    assert upload(manager, content).json()["added"] == 3
    assert Asset.objects.filter(name="Røde mic", location__name="Shelf 1").count() == 2


@pytest.mark.parametrize(
    ("cell", "paise"),
    [
        ("1500", 1500_00),
        ("₹1,50,000", 1_50_000_00),
        ("Rs. 1,500/-", 1500_00),
        ("rs 99.50", 99_50),
        ("1500/day", 1500_00),
        ("1,500 per day", 1500_00),
    ],
)
def test_people_write_amounts_in_many_ways(cell, paise):
    assert reading.amount_in(cell) == paise


@pytest.mark.parametrize("cell", ["call us", "1500-2000", "-5", "1.5.0", "999999999999"])
def test_what_is_not_an_amount_is_a_problem(cell):
    with pytest.raises(ValueError):
        reading.amount_in(cell)


@pytest.mark.parametrize(
    "cell", ["2025-04-30", "30/04/2025", "30-04-2025", "30.04.25", "30 Apr 2025"]
)
def test_the_day_comes_first(cell):
    assert reading.date_in(cell) == date(2025, 4, 30)


@pytest.mark.parametrize(
    ("heading", "means"),
    [
        ("Rent / Day (₹)", "price_per_day"),
        ("RENT PER DAY", "price_per_day"),
        ("Price a day in INR", "price_per_day"),
        ("7 days", "price_per_week"),
        ("Date of purchase", "purchase_date"),
        ("Asset_Tag", "asset_tag"),
    ],
)
def test_headings_have_many_names(heading, means):
    assert set(reading.columns_of(["Item", heading])) == {"name", means}


def test_an_api_key_for_equipment_cannot_fill_the_shop():
    made = api(make_owner()).post(
        "/api/v1/api-keys/", {"name": "Import", "permissions": ["manage_assets"]}
    )
    client = APIClient(headers={"Authorization": f"Bearer {made.json()['key']}"})
    assert upload(client, excel(["Name", "Rent"], ["FX3", 1]), "a.xlsx").status_code == 403
    assert upload(client, excel(["Name"], ["FX3"]), "a.xlsx").status_code == 201
