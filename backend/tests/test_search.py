"""Finding things, with a search engine and without one."""

import pytest
from django.db import connection

from companies.erase import erase_company
from core.models import Asset
from rentals.models import Product
from rentals.services import set_contents
from search import documents, engine, indexing
from search.models import Change, Kind
from search.services import find
from search.tasks import update_search_index

from .factories import api, home, make_asset, make_company, make_employee, make_manager, make_member
from .test_rentals import make_product, paid_rental, practice_money, shop

pytestmark = pytest.mark.django_db
__all__ = ["practice_money", "shop"]


def search(person, words):
    answer = api(person).get("/api/v1/search/", {"q": words})
    assert answer.status_code == 200, answer.json()
    return [hit["title"] for hit in answer.json()["hits"]]


def changes():
    noted = {(change.kind, change.object_id) for change in Change.objects.all()}
    Change.objects.all().delete()
    return noted


class TestWhatIsNoted:
    """PostgreSQL's triggers do this, so no code has to remember it."""

    def test_new_and_changed_and_deleted_things(self):
        asset = make_asset(name="Tripod")
        person = make_employee()
        assert changes() == {("item", asset.pk), ("person", person.pk)}
        Asset.objects.filter(pk=asset.pk).update(name="Big tripod")
        assert changes() == {("item", asset.pk)}
        pk = asset.pk
        asset.delete()
        assert changes() == {("item", pk)}

    def test_nothing_that_is_not_in_a_document(self):
        asset = make_asset()
        changes()
        Asset.objects.update(status=Asset.Status.MAINTENANCE)
        asset.save()  # Writes every column, and none of them is different.
        assert changes() == set()

    def test_a_new_name_for_a_category_or_a_customer_changes_many(self, shop):
        product = make_product(items=2)
        rental = paid_rental(product)
        changes()
        product.category.name = "Flying things"
        product.category.save()
        items = {("item", pk) for pk in product.items.values_list("pk", flat=True)}
        assert changes() == items | {("product", product.pk)}
        rental.customer.full_name = "Someone Else"
        rental.customer.save()
        assert changes() == {("rental", rental.pk)}


@pytest.fixture
def index(settings, monkeypatch):
    """A real search engine, with an empty index."""
    if not settings.SEARCH_URL_FOR_TESTS:
        pytest.skip("Set SEARCH_URL to a running Elasticsearch or OpenSearch.")
    # New documents show up after 20 milliseconds, and not after a second.
    monkeypatch.setitem(documents.INDEX["settings"]["index"], "refresh_interval", "20ms")
    settings.SEARCH_URL = settings.SEARCH_URL_FOR_TESTS
    engine.breaker.paused_until = 0.0
    forget_everything(settings.SEARCH_INDEX)
    yield settings.SEARCH_INDEX
    forget_everything(settings.SEARCH_INDEX)


def forget_everything(name):
    for old in engine.indexes_behind(name):
        engine.delete_index(old)


update = update_search_index  # The worker does this every few seconds.


class TestSearching:
    @pytest.fixture
    def manager(self, index):
        for tag, name in [
            ("CAM-001", "Sony A7 III"),
            ("CAM-002", "Sony FX3"),
            ("CAM-003", "Canon R5"),
            ("LEN-001", "24-70mm f/2.8"),
            ("LEN-002", "70-200mm f/2.8"),
            ("AUD-001", "Shotgun mic"),
            ("DRO-001", "Mapping drone"),
            ("CAM-004", "GoPro Hero 12"),
        ]:
            make_asset(asset_tag=tag, name=name)
        make_employee(full_name="Asha Patel", email="asha@example.com", employee_code="EMP-007")
        manager = make_manager(full_name="Arjun Rao")
        update()
        return manager

    @pytest.mark.parametrize(
        ("words", "best"),
        [
            ("sony fx3", "Sony FX3"),
            ("FX3", "Sony FX3"),
            ("can", "Canon R5"),
            ("cannon", "Canon R5"),
            ("cam-002", "Sony FX3"),
            ("cam 002", "Sony FX3"),
            ("cam002", "Sony FX3"),
            ("24-70", "24-70mm f/2.8"),
            ("24 70", "24-70mm f/2.8"),
            ("70-200mm", "70-200mm f/2.8"),
            ("microphone", "Shotgun mic"),
            ("dorne", "Mapping drone"),
            ("quadcopter", "Mapping drone"),
            ("go pro", "GoPro Hero 12"),
            ("gopro", "GoPro Hero 12"),
            ("asha", "Asha Patel"),
            ("patel asha", "Asha Patel"),
            ("asha@example.com", "Asha Patel"),
            ("emp-007", "Asha Patel"),
        ],
    )
    def test_finds_what_people_mean(self, manager, words, best):
        assert search(manager, words)[0] == best

    def test_something_new_can_be_found_before_the_index_knows_it(self, manager):
        make_asset(name="Zeppelin")
        assert search(manager, "zeppelin") == ["Zeppelin"]

    def test_something_new_is_there_next_to_what_the_index_knows(self, manager):
        make_asset(name="Canon C70")
        assert sorted(search(manager, "canon")) == ["Canon C70", "Canon R5"]
        # It's not in the answer only because it changed.
        make_asset(name="Zeppelin")
        assert sorted(search(manager, "canon")) == ["Canon C70", "Canon R5"]
        update()
        assert sorted(search(manager, "canon")) == ["Canon C70", "Canon R5"]

    def test_says_when_it_is_only_guessing(self, manager):
        client = api(manager)
        assert client.get("/api/v1/search/?q=canon").json()["is_guess"] is False
        assert client.get("/api/v1/search/?q=cannon").json()["is_guess"] is True

    @pytest.mark.parametrize("words", ["zeppelin", '"*?~', "sony zeppelin", "%", "\\"])
    def test_finds_nothing_when_there_is_nothing(self, manager, words):
        assert search(manager, words) == []

    def test_follows_changes(self, manager):
        Asset.objects.filter(asset_tag="DRO-001").update(name="Zeppelin")
        update()
        assert search(manager, "zeppelin") == ["Zeppelin"]
        assert search(manager, "quadcopter") == []
        Asset.objects.filter(asset_tag="DRO-001").delete()
        # Even before the index knows, because the rows come from PostgreSQL.
        assert search(manager, "zeppelin") == []
        update()
        assert find(home().pk, "zeppelin", [Kind.ITEM]).hits == []
        assert not Change.objects.exists()

    def test_members_only_find_items(self, manager):
        member = make_member(full_name="Asha Kumar")
        update()
        assert search(member, "asha") == []
        assert search(member, "canon") == ["Canon R5"]

    def test_managers_find_rentals_by_name_number_and_phone(self, manager, shop):
        rental = paid_rental(make_product("Crane"))
        update()
        for words in ("kabir", rental.reference, "98260 00000", "9826000000", "+91 98260 00000"):
            [hit] = api(manager).get("/api/v1/search/", {"q": words}).json()["hits"]
            assert (hit["kind"], hit["key"]) == ("rental", rental.reference)

    def test_other_companies_stay_hidden_even_from_a_wrong_answer(self, manager, monkeypatch):
        other = make_company()
        secret = make_asset(company=other, name="Secret camera")
        update()
        assert search(manager, "secret") == []
        assert search(make_manager(company=other), "secret") == ["Secret camera"]

        key = documents.key_of(other.pk, "item", secret.pk)
        monkeypatch.setattr(engine, "search", lambda *args: [key])
        assert search(manager, "secret") == []

    def test_a_company_that_leaves_disappears_from_the_index(self, manager):
        company_id = home().pk
        erase_company(company_id)
        update()
        everything = engine.ask("GET", "/kitroom-test/_count")
        assert everything["count"] == 0


class TestTheIndex:
    def documents(self, name):
        hits = engine.ask("POST", f"/{name}/_search", {"size": 100})["hits"]["hits"]
        return {hit["_source"]["title"] for hit in hits}

    def test_old_news_never_replaces_newer(self, index):
        update()
        old, new = (
            {"company_id": 1, "kind": "item", "code": "", "title": title, "text": ""}
            for title in ("Old", "New")
        )
        engine.write(index, [("1:item:1", 6, new)])
        engine.write(index, [("1:item:1", 5, old)])
        engine.write(index, [("1:item:2", 8, None)])
        engine.write(index, [("1:item:2", 7, old)])
        engine.refresh(index)
        assert self.documents(index) == {"New"}

    def test_a_new_definition_builds_a_new_index(self, index, monkeypatch):
        make_asset(name="Tripod")
        update()
        [before] = engine.indexes_behind(index)
        update()
        assert engine.indexes_behind(index) == [before]

        monkeypatch.setattr(documents, "FINGERPRINT", "somethingnew")
        update()
        [after] = engine.indexes_behind(index)
        assert "somethingnew" in after
        assert self.documents(index) == {"Tripod"}
        assert engine.ask("GET", f"/{before}", missing="gone") == "gone"

    def test_a_failed_rebuild_changes_nothing(self, index, monkeypatch):
        make_asset(name="Tripod")
        update()
        before = engine.indexes_behind(index)

        def fail(*args):
            raise engine.EngineError("The disk is full.")

        with monkeypatch.context() as patch:
            patch.setattr(engine, "refresh", fail)
            with pytest.raises(engine.EngineError):
                indexing.rebuild()
        assert engine.indexes_behind(index) == before
        names = engine.ask("GET", f"/{index}-*/_alias")
        assert list(names) == before

    def test_changes_wait_while_the_index_is_built_again(self, index, monkeypatch):
        update()
        make_asset(name="Tripod")

        def someone_builds():
            return False

        with monkeypatch.context() as patch:
            patch.setattr(indexing, "_is_free_to_write", someone_builds)
            assert indexing.catch_up() == 0
        assert Change.objects.count() == 1
        assert indexing.catch_up() == 1


class TestWithoutTheEngine:
    @pytest.fixture
    def manager(self):
        make_asset(asset_tag="CAM-002", name="Sony FX3")
        make_employee(full_name="Asha Patel")
        return make_manager(full_name="Arjun Rao")

    def test_postgresql_searches(self, manager):
        assert search(manager, "fx3 sony") == ["Sony FX3"]
        assert search(manager, "cam-002") == ["Sony FX3"]
        assert search(manager, "ASHA") == ["Asha Patel"]
        assert search(manager, "100%") == []

    def test_one_or_many(self, manager):
        make_asset(name="LED panel 120W"), make_asset(name="Camera battery")
        assert search(manager, "LED panels") == ["LED panel 120W"]
        assert search(manager, "batteries") == ["Camera battery"]
        assert search(manager, "glass") == []

    def test_an_engine_that_is_down_costs_one_try(self, manager, settings, monkeypatch):
        settings.SEARCH_URL = "http://localhost:1"
        engine.breaker.paused_until = 0.0
        tries = []
        request = engine.http.request
        monkeypatch.setattr(
            engine.http, "request", lambda *args, **more: tries.append(1) or request(*args, **more)
        )
        assert search(manager, "sony") == ["Sony FX3"]
        assert search(manager, "sony") == ["Sony FX3"]
        assert len(tries) == 1
        make_asset()
        update_search_index()  # Nothing breaks, and the changes wait.
        assert Change.objects.exists()

    def test_a_question_that_the_engine_refuses_does_not_turn_it_off(self, manager, index):
        # There's no index yet, so it answers with an error.
        assert search(manager, "sony") == ["Sony FX3"]
        assert not engine.breaker.is_paused


class TestTheShop:
    def names(self, **query):
        answer = api(None).get("/api/v1/shops/home/products/", query)
        return [offer["name"] for offer in answer.json()]

    def test_customers_can_make_mistakes(self, shop, index):
        for name in ("Canon R5", "Mapping drone", "Sony FX3"):
            make_product(name)
        update()
        assert self.names(q="cannon") == ["Canon R5"]
        assert self.names(q="uav") == ["Mapping drone"]
        assert self.names() == ["Canon R5", "Mapping drone", "Sony FX3"]

    def test_a_kit_is_found_by_what_is_in_it(self, shop, index):
        camera = make_product("Canon R5")
        kit = make_product("Wedding kit", items=0)
        set_contents(kit, {camera.slug: 1})
        for _ in range(2):  # Before the index knows it, and after that.
            assert sorted(self.names(q="canon")) == ["Canon R5", "Wedding kit"]
            update()
        camera.name = "Nikon Z8"
        camera.save()
        update()
        assert self.names(q="canon") == []
        assert sorted(self.names(q="nikon")) == ["Nikon Z8", "Wedding kit"]
        set_contents(kit, {})
        update()
        assert self.names(q="nikon") == ["Nikon Z8"]

    def test_what_is_hidden_stays_hidden(self, shop, index):
        product = make_product("Canon R5")
        update()
        Product.objects.filter(pk=product.pk).update(is_published=False)
        assert self.names(q="canon") == []
        update()
        assert find(home().pk, "canon", [Kind.PRODUCT], only_public=True).hits == []
        assert find(home().pk, "canon", [Kind.PRODUCT]).of(Kind.PRODUCT) == [product.pk]


def test_the_connection_can_write_after_a_rebuild(index):
    """The lock belongs to the connection, so forgetting to release it would block everyone."""
    indexing.rebuild()
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'")
        assert cursor.fetchone()[0] == 0
