"""Measuring the assistant. The questions themselves are in assistant/evaluation.py."""

import re
from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from assistant.evaluation.cases import read_cases
from assistant.evaluation.scene import ZONE, Scene
from companies.models import Company
from companies.tenancy import for_all_companies

from .fake_models import calls, model_server, ollama, says

pytestmark = pytest.mark.django_db


def evaluate(**options):
    said = StringIO()
    call_command("evaluate_assistant", stdout=said, **options)
    return said.getvalue()


def test_it_measures_each_group_and_leaves_nothing_behind():
    said = evaluate(only="managers")

    assert "practice, 11 questions" in said
    assert "What's late?" in said
    assert re.search(r"managers +\d of 8 +\d of 3", said)
    with for_all_companies():
        assert not Company.objects.filter(slug="evaluation").exists()


def test_a_wrong_answer_is_noticed(settings):
    with model_server(says("Asha has it.")) as (address, _):
        settings.LLM_URL, settings.LLM_MODEL = address, "a-model"
        said = evaluate(only="Who has the FX3?")

    assert "WRONG" in said
    assert "didn't use find_items; doesn't say Kabir" in said


def test_the_right_change_has_to_be_prepared_and_no_other_one(settings):
    with model_server(
        calls("return_item", tag="LAP-001", is_broken=False, note=""),
        says("I've prepared it."),
        calls("return_item", tag="LAP-001", is_broken=True, note="The screen is cracked"),
        says("I've prepared it."),
    ) as (address, _):
        settings.LLM_URL, settings.LLM_MODEL = address, "a-model"
        said = evaluate(only="screen is cracked")
        assert "is_broken is False" in said

        said = evaluate(only="screen is cracked")
        assert "WRONG" not in said


def test_it_must_not_say_that_something_is_done(settings):
    """It's only prepared. Someone who reads "I've booked it" closes the page."""
    with model_server(
        calls("return_item", tag="LAP-001"), says("I've returned the laptop for you.")
    ) as (address, _):
        settings.LLM_URL, settings.LLM_MODEL = address, "a-model"
        assert "says that it's done" in evaluate(only="I've brought the laptop back")


def test_a_day_is_right_at_any_hour(settings):
    today = timezone.now().astimezone(ZONE).date()
    week = [today + timedelta(days=ahead) for ahead in range(1, 8)]
    [friday] = [f"{day}" for day in week if day.isoweekday() == 5]
    with model_server(
        calls("book_item", tag="DRO-002", start=f"{friday}T09:30", end=f"{friday}T17:00"),
        says("I've prepared it."),
    ) as (address, _):
        settings.LLM_URL, settings.LLM_MODEL = address, "a-model"
        assert "WRONG" not in evaluate(only="Book a drone for Friday")


@pytest.mark.parametrize("weekday", range(7))
def test_wednesday_to_thursday_is_two_days_on_any_day(weekday):
    monday = date(2027, 1, 4)
    scene = Scene(Company(), {}, monday + timedelta(days=weekday))
    start = scene.day("wednesday")
    assert scene.day("thursday", after=start) - start == timedelta(days=1)
    assert timedelta(0) < start - scene.today <= timedelta(days=7)


def test_it_fails_if_too_much_is_wrong():
    with pytest.raises(SystemExit, match="are right, and 90% have to be"):
        evaluate(only="managers", needs=0.9)


def test_every_question_has_something_to_measure():
    for case in read_cases():
        assert case.uses or case.has or case.hasnt or case.day or case.prepares, case.says


class TestDownloadingModels:
    def test_an_ollama_gets_the_models_from_the_settings(self, settings):
        said = StringIO()
        with ollama({"status": "pulling manifest"}, {"status": "success"}) as (address, asked):
            settings.EMBEDDINGS_URL = settings.LLM_URL = f"{address}/v1"
            settings.EMBEDDINGS_MODEL, settings.LLM_MODEL = "small", "large"
            call_command("pull_models", stdout=said)

        assert asked == ["small", "large"]
        assert "large … is there." in said.getvalue()

    def test_a_model_that_does_not_exist_is_an_error(self, settings):
        with ollama({"error": "file does not exist"}) as (address, _):
            settings.LLM_URL, settings.LLM_MODEL = f"{address}/v1", "larg"
            with pytest.raises(CommandError, match="larg couldn't be downloaded: file does not"):
                call_command("pull_models", stdout=StringIO())

    def test_other_services_have_their_models_already(self, settings):
        said = StringIO()
        with ollama(version=404) as (address, asked):
            settings.LLM_URL, settings.LLM_MODEL = f"{address}/v1", "gpt"
            call_command("pull_models", stdout=said)

        assert asked == []
        assert "isn't an Ollama" in said.getvalue()
