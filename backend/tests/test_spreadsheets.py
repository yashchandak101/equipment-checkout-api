from io import BytesIO

import openpyxl
import pandas as pd
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from core.models import Asset, Category, Location
from events.models import Event

from .factories import api, home, make_asset, make_company, make_member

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

    assert response.json() == {"added": 2}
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

    assert upload(manager, out.getvalue(), "equipment.xlsx").json() == {"added": 1}


def test_every_problem_is_reported_and_nothing_is_saved(manager):
    make_asset(asset_tag="TAKEN")
    make_asset(company=make_company("other"), asset_tag="OTHERS")
    response = upload(
        manager,
        csv(
            "TAKEN,Camera,Cameras,2026-01-05,,",
            "NEW,,Cameras,2026-01-05,,",
            "DATE,Camera,Cameras,05/01/2026,,",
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
        (b"\xff\xfe\xff", "x.csv"),
        (csv(*["T,N,C,2026-01-01,,"] * 5001).encode(), "x.csv"),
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
    assert upload(manager, file.content, "equipment.xlsx").json() == {"added": 1}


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


def test_the_board_shows_every_item_but_not_who_has_it(manager):
    from .factories import make_checkout, make_employee

    mine, theirs, free = make_asset(), make_asset(), make_asset()
    member = make_member()
    make_checkout(mine, member)
    make_checkout(theirs, make_employee(full_name="Someone Else"))
    make_asset(company=make_company("other"))

    everything = manager.get("/api/v1/board/").json()
    own = api(member).get("/api/v1/board/").json()

    assert everything["total"] == own["total"] == 3
    holders = {item["id"]: (item["is_mine"], item["holder"]) for item in own["items"]}
    assert holders == {
        mine.pk: (True, member.full_name),
        theirs.pk: (False, None),
        free.pk: (False, None),
    }
    assert all(item["due_at"] for item in own["items"] if item["id"] != free.pk)
    assert "Someone Else" in {item["holder"] for item in everything["items"]}
    assert not any(item["is_mine"] for item in everything["items"])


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
