"""Who will probably be late: the clues, the learning, and what managers see."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

from companies.demo import create_demo_company
from companies.models import Company
from core.models import Reservation
from predictions import services, tasks
from predictions.chances import chances_of, while_still_out
from predictions.clues import CLUES, clues_for, length_of, outcomes_of
from predictions.learning import how_long_punctual_ones_take, learn
from predictions.models import LateModel
from predictions.pretend import pretend

from .factories import (
    api,
    home,
    in_days,
    make_asset,
    make_checkout,
    make_company,
    make_employee,
    make_manager,
    make_member,
    make_owner,
)

NOW = datetime(2026, 12, 31, tzinfo=UTC)
URL = "/api/v1/predictions/late/"


def test_no_clue_knows_the_future():
    """Every clue has to be the same if everything after that moment had never happened."""
    table = pretend(600, people=12).drop(columns="chance")
    everything = clues_for(table, NOW, "Asia/Kolkata")
    for row in range(50, 600, 37):
        moment = table["checked_out_at"][row]
        until_then = table[: row + 1].copy()
        until_then["returned_at"] = until_then["returned_at"].where(
            until_then["returned_at"] <= moment
        )
        known_then = clues_for(until_then, moment.to_pydatetime(), "Asia/Kolkata")
        pd.testing.assert_series_equal(known_then.loc[row], everything.loc[row])


def test_clues_count_what_people_would_count():
    day = pd.Timestamp("2026-12-01", tz="UTC")
    rows = [
        # Taken on, due on, back on. In December 2026, the 5th was a Saturday.
        (0, 2, 1),  # In time.
        (1, 2, 4),  # Late. That's certain from day 2 on.
        (3, 4, None),
    ]
    table = pd.DataFrame(
        {
            "id": range(3),
            "holder": "e1",
            "is_customer": False,
            "category_id": 1,
            "asset_id": range(3),
            "checked_out_at": [day + timedelta(days=start) for start, _, _ in rows],
            "due_at": [day + timedelta(days=due) for _, due, _ in rows],
            "returned_at": [back and day + timedelta(days=back) for _, _, back in rows],
        }
    )
    table["returned_at"] = pd.to_datetime(table["returned_at"], utc=True)
    clues = clues_for(table, NOW, "UTC")
    assert clues["holder_count"].tolist() == [0, 0, 2]
    assert clues["holder_late_count"].tolist() == [0, 0, 1]
    assert np.expm1(clues["holding"]).round().tolist() == [0, 1, 1]
    assert clues["is_due_on_weekend"].tolist() == [0, 0, 1]


class TestLearning:
    def test_finds_nearly_everything_that_can_be_found(self):
        """We made these numbers up, so we know the real chances. Nobody can be better."""
        table = pretend(5000, people=60)
        lesson = learn(table.drop(columns="chance"), NOW, "UTC")
        over = outcomes_of(table, NOW)
        over = over[over["due_at"] <= pd.Timestamp(NOW)]
        unseen = over.iloc[int(len(over) * 0.8) :]
        best = roc_auc_score(unseen["is_late"], unseen["chance"])
        report = lesson.report
        assert report["uses"] == "model"
        assert report["rule"]["auc"] < report["model"]["auc"]
        assert best - 0.03 < report["model"]["auc"] <= best + 0.005
        # When it says one in four, it's one in four.
        assert report["model"]["said"] == pytest.approx(report["model"]["was"], abs=0.03)
        assert set(lesson.weights["clues"]) == set(CLUES)

    def test_keeps_the_simple_rule_if_that_is_as_good(self, monkeypatch):
        table = pretend(1500).drop(columns="chance")
        from predictions import learning

        def nonsense(clues, is_late):
            weights = real(clues, is_late)
            return weights | {"weight": [-weight for weight in weights["weight"]]}

        real = learning.fit
        monkeypatch.setattr(learning, "fit", nonsense)
        lesson = learn(table, NOW, "UTC")
        assert lesson.weights is None
        assert lesson.report["uses"] == "rule"

    def test_learns_nothing_from_too_little(self):
        table = pretend(600).drop(columns="chance")
        assert learn(table[:150], NOW, "UTC") is None
        punctual = table.assign(returned_at=table["checked_out_at"])
        assert learn(punctual, NOW, "UTC") is None

    def test_the_closer_the_end_the_likelier_it_gets(self):
        table = outcomes_of(pretend(20_000, people=200), NOW)
        table = table[table["due_at"] <= pd.Timestamp(NOW)]
        still_out = how_long_punctual_ones_take(table[~table["is_late"]])
        returned = table["returned_at"].fillna(pd.Timestamp(NOW))
        for passed in (0.0, 0.5, 0.8, 0.95):
            is_out = returned > table["checked_out_at"] + length_of(table) * passed
            left = table[is_out]
            said = while_still_out(left["chance"], pd.Series(passed, left.index), still_out)
            assert said.mean() == pytest.approx(left["is_late"].mean(), abs=0.02)
        assert left["is_late"].mean() > 2 * table["is_late"].mean()

    def test_three_late_customers_do_not_make_the_fourth_a_certainty(self):
        table = pretend(1000, people=20).drop(columns="chance")
        table.loc[[100, 300, 500], "is_customer"] = True
        table.loc[[100, 300, 500], "returned_at"] = table["due_at"] + timedelta(days=1)
        lesson = learn(table, NOW, "UTC")
        table.loc[999, ["is_customer", "holder"]] = [True, "somebody new"]
        chance = chances_of(clues_for(table, NOW, "UTC"), lesson.weights)
        assert chance[999] < 0.7

    def test_a_new_person_starts_like_everyone_else(self):
        table = pretend(1000).drop(columns="chance")
        table.loc[999, "holder"] = "somebody new"
        clues = clues_for(table, NOW, "UTC")
        usual = outcomes_of(table, NOW)["is_late"].mean()
        assert chances_of(clues, None)[999] == pytest.approx(usual, abs=0.03)


def test_the_api_does_not_load_the_large_library():
    """It takes 80 MB, in every process."""
    check = "import sys, config.urls; print('sklearn' in sys.modules)"
    setup = "import django; django.setup(); "
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", setup + check], capture_output=True, text=True, check=True
    )
    assert done.stdout.split() == ["False"]


def often_late(person, times=8, late=6):
    """Someone with a history."""
    for number in range(times):
        start = in_days(-60 + number * 5)
        due = start + timedelta(days=2)
        days = 4 if number < late else 1
        make_checkout(
            make_asset(),
            person,
            checked_out_at=start,
            due_at=due,
            returned_at=start + timedelta(days=days),
        )


@pytest.mark.django_db
class TestWarnings:
    @pytest.fixture(autouse=True)
    def switched_on(self):
        Company.objects.filter(pk=home().pk).update(predicts_late=True)

    def test_says_who_and_why_and_who_has_to_wait(self):
        kabir, asha = make_member(full_name="Kabir"), make_member(full_name="Asha")
        often_late(kabir)
        often_late(asha, late=0)
        camera = make_asset(asset_tag="CAM-1")
        wanted = make_checkout(camera, kabir, due_at=in_days(2))
        make_checkout(make_asset(), asha, due_at=in_days(2))
        for start, name in ((2.5, "Divya"), (3.5, "Rohan")):
            Reservation.objects.create(
                company=home(),
                asset=camera,
                employee=make_employee(full_name=name),
                starts_at=in_days(start),
                ends_at=in_days(start + 0.5),
            )

        answer = api(make_manager()).get(URL).json()

        [warning] = answer["checkouts"]
        assert (warning["id"], warning["holder"]) == (wanted.pk, "Kabir")
        assert warning["email"] == kabir.email
        assert 0.4 < warning["chance"] < 0.7
        assert warning["reasons"] == [{"clue": "holder_late", "late": 6, "of": 8}]
        assert warning["next_booking"]["holder"] == "Divya"
        assert answer["test"] is None  # Nothing was learned yet, so it's the simple rule.
        assert answer["usual"] == pytest.approx(6 / 16, abs=0.001)

    def test_only_about_what_is_due_soon(self):
        kabir = make_member()
        often_late(kabir)
        late = make_checkout(make_asset(), kabir, checked_out_at=in_days(-9), due_at=in_days(-1))
        make_checkout(make_asset(), kabir, due_at=in_days(20))
        soon = make_checkout(make_asset(), kabir, due_at=in_days(3))
        found = api(make_manager()).get(URL).json()["checkouts"]
        assert [warning["id"] for warning in found] == [soon.pk]
        assert late.pk != soon.pk

    def test_something_that_came_back_disappears_at_once(self):
        kabir, manager = make_member(), api(make_manager())
        often_late(kabir)
        checkout = make_checkout(make_asset(), kabir, due_at=in_days(3))
        assert len(manager.get(URL).json()["checkouts"]) == 1
        manager.post(f"/api/v1/checkouts/{checkout.pk}/return/", {})
        assert manager.get(URL).json()["checkouts"] == []

    def test_uses_what_was_learned(self):
        kabir = make_member()
        # Not too often. Otherwise, it's nearly certain already when it's due on a weekend, and
        # the time that has passed says nothing new.
        often_late(kabir, late=4)
        make_checkout(make_asset(), kabir, checked_out_at=in_days(-4), due_at=in_days(0.2))
        manager = api(make_manager())
        by_the_rule = manager.get(URL).json()["checkouts"][0]["chance"]
        lesson = learn(pretend(3000).drop(columns="chance"), NOW, "UTC")
        LateModel.objects.create(
            company=home(),
            weights=lesson.weights,
            still_out=lesson.still_out,
            report=lesson.report,
        )
        answer = manager.get(URL).json()
        assert answer["test"]["model"]["auc"] > answer["test"]["rule"]["auc"]
        assert answer["checkouts"][0]["chance"] != by_the_rule
        reasons = answer["checkouts"][0]["reasons"]
        assert reasons[-1] == {"clue": "still_out", "late": None, "of": None}
        assert {reason["clue"] for reason in reasons} <= {*CLUES, "still_out"}

    def test_only_managers_see_it(self):
        assert api(make_member()).get(URL).status_code == 403

    def test_a_key_without_that_permission_sees_no_addresses(self):
        kabir = make_member()
        often_late(kabir)
        make_checkout(make_asset(), kabir, due_at=in_days(3))
        key = api(make_owner()).post(
            "/api/v1/api-keys/", {"name": "Screen", "permissions": ["view_reports"]}
        )
        program = api(None)
        program.credentials(HTTP_AUTHORIZATION=f"Bearer {key.json()['key']}")
        [warning] = program.get(URL).json()["checkouts"]
        assert (warning["holder"], warning["email"]) == (kabir.full_name, "")

    def test_a_company_has_to_want_it(self):
        Company.objects.update(predicts_late=False)
        answer = api(make_manager()).get(URL)
        assert (answer.status_code, answer.json()["code"]) == (409, "predictions_are_off")

    def test_never_looks_at_another_company(self):
        rival = make_company("rival")
        Company.objects.filter(pk=rival.pk).update(predicts_late=True)
        theirs = make_member(company=rival)
        for number in range(8):
            start = in_days(-60 + number * 5)
            make_checkout(
                make_asset(company=rival),
                theirs,
                checked_out_at=start,
                due_at=start + timedelta(days=1),
                returned_at=start + timedelta(days=3),
            )
        make_checkout(make_asset(company=rival), theirs, due_at=in_days(2))
        ours = api(make_manager()).get(URL).json()
        assert (ours["usual"], ours["checkouts"]) == (None, [])
        assert len(api(make_manager(company=rival)).get(URL).json()["checkouts"]) == 1

    def test_answers_an_empty_company(self):
        assert api(make_manager()).get(URL).json()["checkouts"] == []


@pytest.mark.django_db
class TestEveryNight:
    def test_a_demo_has_enough_to_learn_from(self):
        """Its people have habits, so there's something to find."""
        company = create_demo_company().company
        tasks.learn_from(str(company.pk))
        model = LateModel.objects.get()
        assert model.report["tested_on"] > 50
        assert model.report["model"]["auc"] > 0.6

    def test_only_companies_that_want_it(self, monkeypatch):
        asked = []
        monkeypatch.setattr(tasks.learn_from, "delay", asked.append)
        wants = make_company("wants")
        make_company("does-not")
        demo = make_company("demo")
        Company.objects.filter(pk__in=[wants.pk, demo.pk]).update(predicts_late=True)
        Company.objects.filter(pk=demo.pk).update(erase_after=in_days(1))
        tasks.learn()
        assert asked == [str(wants.pk)]

    def test_switching_it_on_starts_to_learn_right_away(self, monkeypatch):
        woken = []
        monkeypatch.setattr("companies.views.wake", lambda *task: woken.append(task))
        owner = make_owner()
        for value in (False, True, True):
            api(owner).patch("/api/v1/company/", {"predicts_late": value})
        assert woken == [("predictions.tasks.learn_from", str(owner.company_id))]

    def test_old_models_go_away(self, monkeypatch):
        monkeypatch.setattr(services, "MODELS_TO_KEEP", 2)
        company = create_demo_company().company
        for _ in range(4):
            services.learn_from(company)
        assert LateModel.objects.count() == 2
