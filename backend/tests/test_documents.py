"""Manuals and house rules: from the file to the passage that answers a question."""

from datetime import timedelta
from io import BytesIO
from itertools import pairwise

import pytest
import urllib3
from celery.exceptions import SoftTimeLimitExceeded
from django.utils import timezone
from docx import Document as WordFile
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from common import storage
from companies.demo import create_demo_company
from companies.erase import erase_company
from documents import meaning, reading, services, tasks
from documents.models import NUMBERS, Document, Passage
from documents.search import find_passages

from .factories import api, home, make_company, make_manager, make_member
from .fake_embeddings import embedding_server

URL = "/api/v1/documents/"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def pdf(*pages: str, password: str = "") -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for text in pages:
        page = writer.add_blank_page(width=595, height=842)
        lines = "".join(f"({line}) Tj 0 -20 Td " for line in text.split("\n"))
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 50 780 Td {lines}ET".encode())
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
    if password:
        writer.encrypt(password)
    file = BytesIO()
    writer.write(file)
    return file.getvalue()


def word(*parts: str | list[list[str]]) -> bytes:
    file, out = WordFile(), BytesIO()
    for part in parts:
        if isinstance(part, list):
            table = file.add_table(len(part), len(part[0]))
            for row, texts in zip(table.rows, part, strict=True):
                for cell, text in zip(row.cells, texts, strict=True):
                    cell.text = text
        elif part.startswith("# "):
            file.add_heading(part[2:])
        else:
            file.add_paragraph(part)
    file.save(out)
    return out.getvalue()


class TestReading:
    def test_a_passage_knows_its_heading(self):
        text = "# Drone\n\n## Power\n\nIt lasts long.\n\nCharge it slowly.\n## Wind\nNot over 10."
        passages, pages = reading.read(text.encode(), "TEXT")
        assert [(p.heading, p.text) for p in passages] == [
            ("Power", "It lasts long.\nCharge it slowly."),
            ("Wind", "Not over 10."),
        ]
        assert pages is None

    def test_a_pdf_knows_its_pages(self):
        passages, pages = reading.read(pdf("The camera", "", "The equip-\nment room"), "PDF")
        assert pages == 3
        assert [(p.page, p.text) for p in passages] == [
            (1, "The camera"),
            # It starts with the end of the last one, in case a sentence goes on.
            (3, "The camera\nThe equipment room"),
        ]

    def test_a_word_file_keeps_its_headings_and_tables(self):
        table = [["Lamp", "3 h"], ["Camera", "2 h"]]
        content = word("# Power", "Use the red charger.", table, "Done.")
        [passage], _ = reading.read(content, "WORD")
        assert passage.heading == "Power"
        assert passage.text == "Use the red charger.\nLamp, 3 h\nCamera, 2 h\nDone."

    def test_a_small_file_that_unpacks_to_gigabytes_is_refused(self, monkeypatch):
        monkeypatch.setattr(reading, "MOST_UNPACKED", 1000)
        with pytest.raises(reading.CannotRead, match="too much"):
            reading.read(word("Hello"), "WORD")

    def test_long_texts_are_cut_between_sentences_and_nothing_is_lost(self):
        sentences = [f"This is sentence number {n}." for n in range(400)]
        passages, _ = reading.read(" ".join(sentences).encode(), "TEXT")
        assert len(passages) > 5
        assert all(len(p.text) <= reading.LONGEST + reading.REPEATED for p in passages)
        assert all(p.text.endswith(".") for p in passages)
        everything = " ".join(p.text for p in passages)
        assert all(sentence in everything for sentence in sentences)

    def test_neighbours_share_a_few_words(self):
        """An answer that's on the border is in one of them completely."""
        paragraphs = "\n\n".join(f"Paragraph {n}. " + "Some words. " * 25 for n in range(12))
        passages, _ = reading.read(paragraphs.encode(), "TEXT")
        for before, after in pairwise(passages):
            assert after.text.split("\n")[0] in before.text

    @pytest.mark.parametrize(
        ("content", "kind", "reason"),
        [
            (b"not a pdf", "PDF", "PDF"),
            (b"not a word file", "WORD", "Word"),
            (b"\xff\xfe\x00nonsense", "TEXT", "text file"),
            (b"   \n\n ", "TEXT", "no text"),
            (pdf(""), "PDF", "no text"),
            (pdf("secret", password="1234"), "PDF", "password"),
        ],
    )
    def test_says_why_it_cannot_read_something(self, content, kind, reason):
        with pytest.raises(reading.CannotRead, match=reason):
            reading.read(content, kind)


def add(person, content, title="Manual", content_type="text/markdown"):
    data = {"title": title, "content_type": content_type, "size": len(content)}
    answer = api(person).post(URL, data)
    assert answer.status_code == 201, answer.json()
    headers = {"Content-Type": content_type}
    upload = urllib3.request("PUT", answer.json()["upload_url"], body=content, headers=headers)
    assert upload.status == 200
    return answer.json()["document"]["id"]


def make_document(text, title="Manual", company=None):
    company = company or home()
    document = Document.objects.create(company=company, title=title, kind="TEXT", size=len(text))
    storage.write(document.key, text.encode(), "text/plain")
    services.read(document)
    return document


def ask(person, question):
    return api(person).get(URL + "search/", {"q": question}).json()


@pytest.mark.django_db
class TestDocuments:
    def test_from_the_upload_to_the_answer(self):
        manager, member = make_manager(), make_member()
        document_id = add(
            manager, pdf("The wind", "Do not fly over 10 meters"), "Drone", "application/pdf"
        )
        waiting = api(member).get(f"{URL}{document_id}/").json()
        assert (waiting["status"], waiting["url"]) == ("WAITING", None)

        assert api(manager).post(f"{URL}{document_id}/uploaded/").status_code == 202
        tasks.read_document(document_id)

        [document] = api(member).get(URL).json()["results"]
        assert (document["status"], document["pages"]) == ("READY", 2)
        assert urllib3.request("GET", document["url"]).data.startswith(b"%PDF")
        [passage, *_] = ask(member, "How many meters can I fly?")["passages"]
        assert (passage["title"], passage["page"]) == ("Drone", 2)
        assert passage["url"].endswith("#page=2")

    def test_only_managers_add_and_remove_them(self):
        document, member = make_document("Rules"), api(make_member())
        data = {"title": "Mine", "content_type": "text/plain", "size": 3}
        assert member.post(URL, data).status_code == 403
        assert member.patch(f"{URL}{document.pk}/", {"title": "Mine"}).status_code == 403
        assert member.delete(f"{URL}{document.pk}/").status_code == 403
        manager = api(make_manager())
        renamed = manager.patch(f"{URL}{document.pk}/", {"title": "House rules"})
        assert renamed.json()["title"] == "House rules"
        assert manager.delete(f"{URL}{document.pk}/").status_code == 204
        assert storage.read(document.key) is None
        assert not Passage.objects.exists()

    def test_other_kinds_of_files_are_refused(self, manager):
        page = {"title": "Page", "content_type": "text/html", "size": 10}
        assert manager.post(URL, page).status_code == 400
        huge = {"title": "Film", "content_type": "text/plain", "size": services.MOST_BYTES + 1}
        assert manager.post(URL, huge).status_code == 400

    def test_the_title_says_what_a_manual_is_about(self):
        make_document("# Power\n\nIt lasts for 95 minutes.", title="Sony FX3")
        make_document("# Power\n\nIt lasts for 38 minutes.", title="Mapping drone")
        [best, *_] = ask(make_member(), "How long does the drone last?")["passages"]
        assert (best["title"], best["heading"]) == ("Mapping drone", "Power")

    def test_a_heading_counts_more_than_the_text(self):
        make_document("# Sound\n\nThe charger hums a bit.\n\n# Charger\n\nIt's next to the door.")
        [best, other] = ask(make_member(), "charger")["passages"]
        assert (best["heading"], other["heading"]) == ("Charger", "Sound")

    def test_a_broken_file_says_what_is_wrong(self):
        manager = make_manager()
        document_id = add(manager, b"nonsense", content_type="application/pdf")
        tasks.read_document(document_id)
        document = api(manager).get(f"{URL}{document_id}/").json()
        assert document["status"] == "BROKEN"
        assert document["problem"] == "This doesn't look like a PDF file."

    def test_gives_up_on_what_takes_forever(self, monkeypatch):
        def takes_forever(document):
            raise SoftTimeLimitExceeded

        document_id = add(make_manager(), b"Hello")
        monkeypatch.setattr(services, "read", takes_forever)
        tasks.read_document(document_id)
        assert "too long" in Document.objects.get().problem

    def test_deleting_it_while_it_is_read_is_fine(self, monkeypatch):
        document = make_document("Hello")
        reads = reading.read

        def someone_deletes_it(content, kind):
            Document.objects.all().delete()
            return reads(content, kind)

        monkeypatch.setattr(reading, "read", someone_deletes_it)
        services.read(document)
        assert not Passage.objects.exists()

    def test_reading_twice_changes_nothing(self):
        document = make_document("One.\n\n# Two\n\nThree.")
        services.read(document)
        assert list(Passage.objects.values_list("number", flat=True)) == [1, 2]

    def test_nobody_finds_another_companys_passages(self):
        make_document("The secret code is 1234.", company=make_company("rival"))
        ours = make_member()
        assert ask(ours, "What is the secret code?")["passages"] == []
        assert api(ours).get(URL).json()["results"] == []

    def test_a_company_that_leaves_takes_everything_along(self):
        document = make_document("Rules")
        erase_company(document.company_id)
        assert not Document.objects.exists()
        assert storage.read(document.key) is None

    def test_looks_after_what_was_missed(self, monkeypatch):
        read = []
        monkeypatch.setattr(tasks.read_document, "delay", read.append)
        now = timezone.now()
        minutes = {"just now": 0, "missed": 5, "never sent": 2 * 24 * 60}
        documents = {
            name: Document.objects.create(
                company=home(),
                title=name,
                kind="TEXT",
                size=1,
                created_at=now - timedelta(minutes=ago),
            )
            for name, ago in minutes.items()
        }
        tasks.look_after_documents()
        assert str(documents["missed"].pk) in read
        assert str(documents["just now"].pk) not in read
        assert {d.title for d in Document.objects.all()} == {"just now", "missed"}

    def test_a_demo_has_a_few(self):
        company = create_demo_company().company
        waiting = Document.objects.filter(status="WAITING")
        assert "The rules of the house" in waiting.values_list("title", flat=True)
        for _ in range(2):  # The second time, there's nothing left to do.
            tasks.write_examples(str(company.pk))
        assert (waiting.count(), Document.objects.count()) == (0, 3)
        [best, *_] = find_passages(company.pk, "What do I do with a broken camera?").passages
        assert best.heading == "When something breaks"


DRONE = """
# Power

Connect the adapter until the light is green.

# Storm

Stay on the ground when it blows.

# Paint

The body is grey.
"""


@pytest.mark.django_db
class TestMeaning:
    @pytest.fixture
    def server(self, settings):
        with embedding_server() as (url, asked, state):
            settings.EMBEDDINGS_URL = url
            settings.EMBEDDINGS_KEY = "secret"
            meaning.breaker.paused_until = 0
            yield asked, state
        meaning.breaker.paused_until = 0

    def test_finds_an_answer_that_uses_other_words(self, server):
        make_document(DRONE)
        question = "Can I fly when it is stormy?"
        assert find_passages(home().pk, question).passages == []
        tasks.find_meanings()
        found = find_passages(home().pk, question)
        assert found.by_meaning
        assert [passage.heading for passage in found.passages] == ["Storm"]

    def test_asks_the_way_the_model_wants_it(self, server):
        asked, _ = server
        make_document(DRONE)
        tasks.find_meanings()
        find_passages(home().pk, "charger")
        passages, question = asked[0], asked[-1]
        assert passages["path"] == "/v1/embeddings"
        assert passages["key"] == "Bearer secret"
        assert passages["input"][0].startswith("title: Manual | text: Power\n")
        assert question["input"] == ["task: search result | query: charger"]

    def test_a_new_title_is_part_of_the_meaning(self, server):
        document = make_document("# Sizes\n\nIt weighs two kilos.", title="Lamp")
        tasks.find_meanings()
        renamed = api(make_manager()).patch(f"{URL}{document.pk}/", {"title": "Battery"})
        assert renamed.status_code == 200
        assert Passage.objects.get().read_by == ""
        tasks.find_meanings()
        assert find_passages(home().pk, "charger").passages

    def test_a_name_is_found_even_if_it_means_nothing(self, server):
        make_document(
            "# Chargers\n\nThe CG-A20 is for the large camera.\n\n# Cards\n\nThey're red."
        )
        tasks.find_meanings()
        found = find_passages(home().pk, "CG-A20")
        assert [passage.heading for passage in found.passages] == ["Chargers"]

    def test_says_nothing_about_something_else(self, server):
        """One word in common isn't enough."""
        make_document("# Color\n\nBoth lights have to match.")
        assert find_passages(home().pk, "Who won the cricket match?").passages
        tasks.find_meanings()
        assert find_passages(home().pk, "Who won the cricket match?").passages == []

    def test_a_new_passage_has_its_words_until_someone_reads_it(self, server):
        make_document(DRONE)
        tasks.find_meanings()
        make_document("# Cleaning\n\nUse a dry cloth.", title="Lamp")
        found = find_passages(home().pk, "Which cloth do I use?")
        assert found.by_meaning
        assert [passage.heading for passage in found.passages] == ["Cleaning"]

    def test_what_both_searches_like_comes_first(self, server):
        make_document("# A\n\nThe charger.\n\n# B\n\nThe battery.\n\n# C\n\nCharger and battery.")
        tasks.find_meanings()
        [best, *_] = find_passages(home().pk, "battery charger").passages
        assert best.heading == "C"

    def test_words_have_to_do_when_the_server_is_away(self, server):
        _, state = server
        make_document(DRONE)
        tasks.find_meanings()
        state["status"] = 500
        found = find_passages(home().pk, "Which adapter?")
        assert (found.by_meaning, found.passages[0].heading) == (False, "Power")
        assert meaning.breaker.is_paused

    def test_a_new_document_waits_until_the_server_is_back(self, server):
        _, state = server
        state["status"] = 500
        make_document(DRONE)
        tasks.find_meanings()
        assert Passage.objects.filter(meaning=None).count() == 3
        state["status"] = 200
        tasks.find_meanings()  # Too soon: it's still in the pause.
        assert Passage.objects.filter(meaning=None).count() == 3
        meaning.breaker.paused_until = 0
        tasks.find_meanings()
        assert not Passage.objects.filter(meaning=None).exists()

    def test_another_model_reads_everything_again(self, server, settings):
        make_document(DRONE)
        tasks.find_meanings()
        settings.EMBEDDINGS_MODEL = "another-one"
        # Its numbers can't be compared with the old ones, so these don't count any more.
        assert find_passages(home().pk, "stormy").passages == []
        tasks.find_meanings()
        assert {p.read_by for p in Passage.objects.all()} == {"another-one"}
        assert find_passages(home().pk, "stormy").passages[0].heading == "Storm"

    def test_numbers_are_cut_and_scaled(self):
        numbers = meaning.shorten([3.0, 4.0] + [0.0] * 500 + [9.0])
        assert len(numbers) == NUMBERS
        assert numbers[:2] == [0.6, 0.8]
        with pytest.raises(meaning.NoMeaning):
            meaning.shorten([1.0] * 100)

    def test_many_passages_are_done_in_several_rounds(self, server, monkeypatch):
        monkeypatch.setattr(services, "MEANINGS_AT_ONCE", 2)
        again = []
        monkeypatch.setattr(tasks.find_meanings, "delay", lambda: again.append(1))
        make_document(DRONE)
        tasks.find_meanings()
        assert (len(again), Passage.objects.filter(meaning=None).count()) == (1, 1)
        tasks.find_meanings()
        assert (len(again), Passage.objects.filter(meaning=None).count()) == (1, 0)


@pytest.mark.django_db
def test_odd_questions_are_not_a_problem():
    make_document(DRONE)
    for question in ("?!", "the", "a | b & !c", "'); DROP TABLE"):
        assert ask(make_member(), question)["by_meaning"] is False
