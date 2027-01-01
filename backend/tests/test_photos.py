from datetime import timedelta
from io import BytesIO

import pytest
import urllib3
from django.core.management import call_command
from PIL import Image

from common import storage
from companies.erase import erase_company
from core.models import CheckOut
from photos import tasks
from photos.models import Photo

from .factories import api, home, make_asset, make_checkout, make_company, make_member

pytestmark = pytest.mark.django_db

URL = "/api/v1/photos/"
ORIENTATION, GPS, LATITUDE = 0x0112, 0x8825, 2


def picture(width=2400, height=1200, kind="JPEG", sideways=False) -> bytes:
    """Like a phone's: it knows where it was taken, and may be stored on its side."""
    exif = Image.Exif()
    exif[ORIENTATION] = 6 if sideways else 1
    exif.get_ifd(GPS)[LATITUDE] = (22.0, 43.0, 12.0)
    file = BytesIO()
    Image.new("RGB", (width, height), "teal").save(file, kind, exif=exif)
    return file.getvalue()


def ask_for_address(person, content, content_type="image/jpeg"):
    return api(person).post(URL, {"content_type": content_type, "size": len(content)}).json()


def put(address, content, content_type="image/jpeg"):
    headers = {"Content-Type": content_type}
    return urllib3.request("PUT", address, body=content, headers=headers).status


def upload(person, content=None) -> str:
    content = content or picture()
    photo = ask_for_address(person, content)
    assert put(photo["upload_url"], content) == 200
    return photo["id"]


def bring_back(person, photos, checkout=None):
    checkout = checkout or make_checkout(make_asset(), person)
    return api(person).post(f"/api/v1/checkouts/{checkout.pk}/return/", {"photos": photos})


def files_of(company_id) -> list[str]:
    found = storage.ours().list_objects_v2(Bucket="kitroom-tests", Prefix=f"{company_id}/")
    return sorted(item["Key"].rsplit("/", 1)[1] for item in found.get("Contents", []))


def test_a_photo_from_the_phone_to_the_screen():
    member = make_member()
    photo_id = upload(member, picture(sideways=True))
    returned = bring_back(member, [photo_id])
    assert returned.json()["photos"][0]["status"] == "WAITING"

    tasks.prepare_photo(photo_id)

    path = f"/api/v1/checkouts/{returned.json()['id']}/"
    [photo] = api(member).get(path).json()["photos"]
    assert (photo["status"], photo["moment"]) == ("READY", "RETURNED")
    assert (photo["width"], photo["height"]) == (1200, 2400), "it's upright now"
    small = Image.open(BytesIO(urllib3.request("GET", photo["small_url"]).data))
    assert (small.format, small.size) == ("WEBP", (160, 320))
    assert not small.getexif(), "nobody learns where it was taken"
    assert files_of(member.company_id) == ["large", "small"], "the original is gone"


def test_an_address_only_takes_the_file_it_was_made_for():
    content = picture()
    address = ask_for_address(make_member(), content)["upload_url"]

    assert put(address, content + b"more") == 403
    assert put(address, content, "text/html") == 403
    assert put(address, content) == 200


@pytest.mark.parametrize(
    "wrong", [{"size": 16 * 1024 * 1024}, {"content_type": "image/svg+xml"}, {"size": 0}]
)
def test_other_files_are_refused_before_the_upload(wrong):
    data = {"content_type": "image/jpeg", "size": 1000} | wrong
    assert api(make_member()).post(URL, data).status_code == 400


def test_only_your_own_unused_photos_can_be_added():
    member, colleague = make_member(), make_member()
    stranger = make_member(company=make_company("other"))
    used, theirs, foreign = (
        Photo.objects.create(company=person.company, added_by=person)
        for person in (member, colleague, stranger)
    )
    assert bring_back(member, [str(used.pk)]).status_code == 200

    for photo in (used, theirs, foreign):
        checkout = make_checkout(make_asset(), member)
        refused = bring_back(member, [str(photo.pk)], checkout)
        assert refused.json()["code"] == "photo_not_found"
        checkout.refresh_from_db()
        assert checkout.returned_at is None, "the return was undone as well"


@pytest.mark.parametrize(
    "content",
    [b"not a picture at all", picture(kind="GIF"), picture(10_000, 10_000, kind="PNG")],
    ids=["text", "another format", "too many pixels"],
)
@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_what_is_not_a_photo_is_thrown_away(content):
    member = make_member()
    photo_id = upload(member, content)
    bring_back(member, [photo_id])

    tasks.prepare_photo(photo_id)

    assert Photo.objects.get(pk=photo_id).status == "BROKEN"
    assert files_of(member.company_id) == []


def test_missed_photos_get_prepared_and_unused_ones_erased(monkeypatch):
    member = make_member()
    missed, unused, recent = (upload(member) for _ in range(3))
    bring_back(member, [missed])
    old = Photo.objects.filter(pk__in=[missed, unused])
    old.update(created_at=Photo.objects.get(pk=recent).created_at - timedelta(days=2))
    asked_for = []
    monkeypatch.setattr(tasks.prepare_photo, "delay", asked_for.append)

    tasks.tidy_photos()

    assert asked_for == [missed]
    assert set(Photo.objects.values_list("pk", flat=True)) == {
        Photo.objects.get(pk=missed).pk,
        Photo.objects.get(pk=recent).pk,
    }
    assert files_of(member.company_id) == ["original", "original"]


def test_erasing_a_company_erases_its_photos():
    member, other = make_member(), make_member(company=make_company("other"))
    upload(member), upload(other)

    erase_company(member.company_id)

    assert files_of(member.company_id) == []
    assert files_of(other.company_id) == ["original"]
    assert CheckOut.objects.count() == 0


def test_a_backup_has_every_photo_and_brings_them_back(tmp_path):
    member = make_member()
    kept, erased = upload(member), upload(member)
    bring_back(member, [kept])
    tasks.prepare_photo(kept)
    before = storage.read(Photo.objects.get(pk=kept).key("small"))
    call_command("copy_photos", "save", tmp_path)

    storage.erase(f"{member.company_id}/{erased}/")
    call_command("copy_photos", "save", tmp_path)
    storage.erase("")
    call_command("copy_photos", "load", tmp_path)

    assert files_of(member.company_id) == ["large", "small"], "what was erased stays erased"
    photo = Photo.objects.get(pk=kept)
    answer = urllib3.request("GET", storage.address_of(photo.key("small")))
    assert (answer.data, answer.headers["Content-Type"]) == (before, "image/webp")


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (b"%PDF-1.7 ...", "application/pdf"),
        (b"# Rules\n\nBring it back.", "text/plain; charset=utf-8"),
        (b"PK\x03\x04...", "application/octet-stream"),
    ],
)
def test_a_manual_from_a_backup_still_opens_in_the_browser(tmp_path, content, kind):
    key = f"{home().pk}/documents/manual"
    storage.write(key, content, "whatever")
    call_command("copy_photos", "save", tmp_path)
    storage.erase("")
    call_command("copy_photos", "load", tmp_path)
    answer = urllib3.request("GET", storage.address_of(key))
    assert (answer.data, answer.headers["Content-Type"]) == (content, kind)
