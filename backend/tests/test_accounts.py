"""Passwords, the second step, and signing out."""

import re
import time
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from celery import current_app
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.utils import timezone

from common.sealing import unseal
from companies import accounts, second_step
from companies.demo import create_demo_company
from companies.models import Company, Invitation, Login, digest

from .factories import (
    PASSWORD,
    api,
    in_days,
    make_company,
    make_employee,
    make_manager,
    make_member,
    make_owner,
)
from .test_races import all_at_once

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "another-long-password"


@pytest.fixture(autouse=True)
def emails_go_out_right_away(monkeypatch):
    """A test's own transaction never ends, so what waits for the end would wait forever."""
    monkeypatch.setattr("django.db.transaction.on_commit", lambda write: write())


@pytest.fixture(autouse=True)
def workers_are_quick(monkeypatch):
    current_app.loader.import_default_modules()

    def run(task, *arguments):
        current_app.tasks[task](*arguments)
        return True

    monkeypatch.setattr("companies.account_views.ask_worker", run)


@pytest.fixture(autouse=True)
def the_clock_stands_still(monkeypatch):
    """Otherwise a code could get too old between reading and typing it, once in a while."""
    now = time.time()
    monkeypatch.setattr(second_step, "time", SimpleNamespace(time=lambda: now))


@pytest.fixture
def emails_have_to_be_real(settings):
    settings.CONFIRM_EMAILS = True


def sign_in(email, password=PASSWORD, code=""):
    cache.clear()  # These tests try more often than one address may.
    body = {"email": email, "password": password, "code": code}
    return api(None).post("/api/v1/auth/token/", body)


def client_of(answer):
    client = api(None)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {answer.json()['access']}")
    return client


def refresh(answer):
    cache.clear()
    body = {"refresh": answer.json()["refresh"]}
    return api(None).post("/api/v1/auth/token/refresh/", body)


def token_in(email) -> str:
    return re.search(r"token=(\S+)", email.body)[1]


def code_of(person, steps_later: int = 0) -> str:
    """What the app on this person's phone shows."""
    secret = unseal(Login.objects.get(user=person.user).totp_secret)
    now = int(second_step.time.time()) // second_step.STEP_SECONDS
    return second_step.code_at(secret, now + steps_later)


def forget_used_codes(person) -> None:
    """Half a minute later."""
    Login.objects.filter(user=person.user).update(totp_last_step=0)


def turn_on(person) -> list[str]:
    """The second step, the way a person does it. Returns the recovery codes."""
    client = api(person)
    assert client.post("/api/v1/me/second-step/").status_code == 201
    answer = client.post("/api/v1/me/second-step/confirm/", {"code": code_of(person)})
    forget_used_codes(person)
    mail.outbox.clear()
    return answer.json()["recovery_codes"]


class TestForgottenPasswords:
    def ask(self, email):
        return api(None).post("/api/v1/auth/forgot-password/", {"email": email})

    def choose(self, token, password=NEW_PASSWORD):
        body = {"token": token, "password": password}
        return api(None).post("/api/v1/auth/reset-password/", body)

    def test_an_email_leads_back_in(self, mailoutbox):
        member = make_member()

        assert self.ask(member.email.upper()).status_code == 202
        assert self.choose(token_in(mailoutbox[0])).status_code == 204

        assert mailoutbox[0].to == [member.email]
        assert sign_in(member.email).json()["code"] == "wrong_credentials"
        assert sign_in(member.email, NEW_PASSWORD).status_code == 200
        assert mailoutbox[1].subject == "Your password was changed"

    def test_the_answer_does_not_say_who_has_an_account(self, mailoutbox):
        known, unknown = self.ask(make_member().email), self.ask("nobody@example.com")

        assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
        assert len(mailoutbox) == 1

    def test_a_link_works_once(self, mailoutbox):
        self.ask(make_member().email)
        token = token_in(mailoutbox[0])

        assert self.choose(token).status_code == 204
        assert self.choose(token, "yet-another-password").json()["code"] == "reset_link_not_valid"

    def test_a_link_works_for_an_hour(self, mailoutbox, monkeypatch):
        self.ask(make_member().email)
        later = accounts.reset_tokens._now() + timedelta(minutes=61)
        monkeypatch.setattr(accounts.reset_tokens, "_now", lambda: later)

        assert self.choose(token_in(mailoutbox[0])).status_code == 410

    @pytest.mark.parametrize("token", ["", ".", "x", "MQ.x", "Ł.x", "MQ", "999999999999.a-b"])
    def test_a_made_up_link_is_refused(self, token):
        assert self.choose(token or " ").status_code in (400, 410)

    def test_a_link_is_only_good_for_its_own_account(self, mailoutbox):
        mine, theirs = make_member(), make_member()
        self.ask(mine.email)
        self.ask(theirs.email)
        secret = token_in(mailoutbox[0]).partition(".")[2]
        their_id = token_in(mailoutbox[1]).partition(".")[0]

        assert self.choose(f"{their_id}.{secret}").status_code == 410

    def test_a_password_that_everyone_guesses_is_refused(self, mailoutbox):
        self.ask(make_member().email)
        refused = self.choose(token_in(mailoutbox[0]), "password123")
        assert set(refused.json()["errors"]) == {"password"}

    def test_it_signs_out_whoever_is_in(self, mailoutbox):
        """That may be the reason for the new password."""
        member = make_member()
        stranger = sign_in(member.email)
        self.ask(member.email)
        self.choose(token_in(mailoutbox[0]))

        assert client_of(stranger).get("/api/v1/me/").status_code == 401
        assert refresh(stranger).status_code == 401

    def test_it_does_not_replace_the_second_step(self, mailoutbox):
        member = make_member()
        turn_on(member)
        self.ask(member.email)
        self.choose(token_in(mail.outbox[0]))

        assert sign_in(member.email, NEW_PASSWORD).json()["code"] == "code_needed"

    def test_nobody_gets_a_hundred_emails(self, mailoutbox):
        member = make_member()
        for _ in range(8):
            assert self.ask(member.email).status_code == 202
        assert len(mailoutbox) == 2

    def test_people_without_a_password_get_no_link(self, mailoutbox):
        """Everyone in a demo company has an invented address."""
        self.ask(create_demo_company().email)
        assert mailoutbox == []

    def test_it_works_without_the_queue(self, mailoutbox, monkeypatch):
        monkeypatch.setattr("companies.account_views.ask_worker", lambda *task: False)
        self.ask(make_member().email)
        assert len(mailoutbox) == 1


class TestChangingAPassword:
    def change(self, client, current=PASSWORD, password=NEW_PASSWORD):
        body = {"current": current, "password": password}
        return client.post("/api/v1/me/password/", body)

    def test_everyone_else_is_signed_out(self):
        member = make_member()
        here, elsewhere = sign_in(member.email), sign_in(member.email)

        answer = self.change(client_of(here))

        assert client_of(answer).get("/api/v1/me/").status_code == 200
        assert client_of(elsewhere).get("/api/v1/me/").status_code == 401
        assert refresh(elsewhere).status_code == 401
        assert refresh(answer).status_code == 200
        assert sign_in(member.email, NEW_PASSWORD).status_code == 200

    def test_it_needs_the_old_one(self):
        """An open laptop isn't enough."""
        answer = self.change(api(make_member()), current="a-wrong-guess")
        assert (answer.status_code, answer.json()["code"]) == (403, "wrong_password")

    def test_people_in_a_demo_have_none(self):
        answer = self.change(api(create_demo_company()))
        assert answer.json()["code"] == "no_password"


class TestSigningOut:
    def test_a_copy_of_the_session_stops_working(self):
        answer = sign_in(make_member().email)
        body = {"refresh": answer.json()["refresh"]}

        assert api(None).post("/api/v1/auth/sign-out/", body).status_code == 204
        assert refresh(answer).status_code == 401
        # It's fine to press the button twice.
        assert api(None).post("/api/v1/auth/sign-out/", body).status_code == 204

    def test_everywhere_else(self):
        member = make_member()
        lost_phone, here = sign_in(member.email), sign_in(member.email)

        answer = client_of(here).post("/api/v1/me/sign-out-everywhere/")

        assert client_of(lost_phone).get("/api/v1/me/").status_code == 401
        assert refresh(lost_phone).status_code == 401
        assert client_of(answer).get("/api/v1/me/").status_code == 200

    def test_it_counts_for_all_of_someones_companies(self):
        member = make_member(company=make_company("one"))
        make_member(company=make_company("two"), user=member.user, email=member.email)
        here = client_of(sign_in(member.email))
        there = here.post("/api/v1/auth/switch/", {"company": "two"})

        here.post("/api/v1/me/sign-out-everywhere/")

        assert client_of(there).get("/api/v1/me/").status_code == 401

    def test_others_stay_signed_in(self):
        other = sign_in(make_member().email)
        api(make_member()).post("/api/v1/me/sign-out-everywhere/")
        assert client_of(other).get("/api/v1/me/").status_code == 200


class TestTheSecondStep:
    @pytest.mark.parametrize(
        ("seconds", "code"),
        [
            (59, "287082"),
            (1111111109, "081804"),
            (1111111111, "050471"),
            (1234567890, "005924"),
            (2000000000, "279037"),
        ],
    )
    def test_the_codes_are_the_same_as_in_every_app(self, seconds, code):
        """These are in RFC 6238 itself, with eight digits. Apps show the last six."""
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        assert second_step.code_at(secret, seconds // second_step.STEP_SECONDS) == code

    def test_from_then_on_a_password_is_not_enough(self, mailoutbox):
        member = make_member()
        started = api(member).post("/api/v1/me/second-step/").json()

        assert started["link"].startswith("otpauth://totp/Kitroom%3Amember")
        assert started["secret"] in started["link"]
        # Nothing has changed until the app proves that it has the secret.
        assert sign_in(member.email).status_code == 200

        path = "/api/v1/me/second-step/confirm/"
        assert api(member).post(path, {"code": "000000"}).json()["code"] == "wrong_code"
        codes = api(member).post(path, {"code": code_of(member)}).json()["recovery_codes"]
        forget_used_codes(member)

        assert len(set(codes)) == 10
        refused = sign_in(member.email)
        assert (refused.status_code, refused.json()["code"]) == (401, "code_needed")
        assert sign_in(member.email, "wrong", code_of(member)).json()["code"] == "wrong_credentials"
        assert sign_in(member.email, code="123456").json()["code"] == "wrong_code"
        assert sign_in(member.email, code=code_of(member)).status_code == 200
        assert mailoutbox[0].subject == "Signing in needs a code now"
        about = api(member).get("/api/v1/me/login/").json()
        assert about == {"has_password": True, "has_second_step": True, "recovery_codes_left": 10}

    def test_a_code_works_once(self):
        """Whoever looked over someone's shoulder can't use it again."""
        member = make_member()
        turn_on(member)
        code = code_of(member)

        assert sign_in(member.email, code=code).status_code == 200
        assert sign_in(member.email, code=code).json()["code"] == "wrong_code"

    def test_clocks_can_be_half_a_minute_apart(self):
        member = make_member()
        turn_on(member)

        for steps_later, status in [(-3, 403), (-1, 200), (0, 200), (1, 200), (3, 403)]:
            answer = sign_in(member.email, code=code_of(member, steps_later))
            assert answer.status_code == status, steps_later

    def test_a_code_can_have_a_space_in_the_middle(self):
        """That's how the apps show it."""
        member = make_member()
        turn_on(member)
        code = code_of(member)
        assert sign_in(member.email, code=f" {code[:3]} {code[3:]}").status_code == 200

    @pytest.mark.parametrize("code", ["٣٣٣٣٣٣", "abc", "-", "🙈" * 6, "0" * 40])
    def test_nonsense_is_only_wrong(self, code):
        member = make_member()
        turn_on(member)
        assert sign_in(member.email, code=code).json()["code"] == "wrong_code"

    def test_a_recovery_code_works_once_and_says_so(self, mailoutbox):
        member = make_member()
        code = turn_on(member)[3]

        # People write them down, and type them in their own way.
        assert sign_in(member.email, code=code.lower().replace("-", " ")).status_code == 200
        assert "You have 9 left" in mail.outbox[0].body
        assert sign_in(member.email, code=code).json()["code"] == "wrong_code"
        assert api(member).get("/api/v1/me/login/").json()["recovery_codes_left"] == 9

    def test_ten_wrong_codes_in_a_row_close_the_door(self, mailoutbox):
        member = make_member()
        turn_on(member)

        answers = [sign_in(member.email, code="000000").json()["code"] for _ in range(11)]

        assert answers == ["wrong_code"] * 10 + ["too_many_wrong_codes"]
        assert sign_in(member.email, code=code_of(member)).status_code == 403
        [warning] = mail.outbox
        assert warning.subject == "Someone knows your password"

        # A new password opens it again.
        api(None).post("/api/v1/auth/forgot-password/", {"email": member.email})
        body = {"token": token_in(mail.outbox[1]), "password": NEW_PASSWORD}
        api(None).post("/api/v1/auth/reset-password/", body)
        assert sign_in(member.email, NEW_PASSWORD, code_of(member)).status_code == 200

    def test_a_right_code_forgives_the_wrong_ones(self):
        member = make_member()
        turn_on(member)
        for _ in range(3):
            for _ in range(6):
                sign_in(member.email, code="000000")
            forget_used_codes(member)
            assert sign_in(member.email, code=code_of(member)).status_code == 200

    @pytest.mark.django_db(transaction=True)
    def test_a_hundred_guesses_at_the_same_moment_are_still_ten(self, monkeypatch):
        member = make_member()
        turn_on(member)
        looked_at = []
        is_right = second_step.is_right
        monkeypatch.setattr(
            second_step, "is_right", lambda *tried: looked_at.append(1) or is_right(*tried)
        )

        def guess():
            return api(None).post(
                "/api/v1/auth/token/",
                {"email": member.email, "password": PASSWORD, "code": "000000"},
                # The limit for one address is a different wall. Here, each guess has its own.
                REMOTE_ADDR=f"203.0.113.{len(looked_at)}",
            )

        monkeypatch.setattr("common.throttling.FailOpen.allow_request", lambda *request: True)
        answers = [answer for _ in range(5) for answer in all_at_once([guess] * 20)]

        assert {answer.status_code for answer in answers} == {403}
        assert len(looked_at) == accounts.MOST_WRONG_CODES

    def test_turning_it_off_needs_the_password(self):
        member = make_member()
        turn_on(member)
        path = "/api/v1/me/second-step/stop/"

        assert api(member).post(path, {"password": "a-guess"}).json()["code"] == "wrong_password"
        assert sign_in(member.email).json()["code"] == "code_needed"
        assert api(member).post(path, {"password": PASSWORD}).json()["has_second_step"] is False
        assert sign_in(member.email).status_code == 200
        assert mail.outbox[0].subject == "Signing in doesn't need a code any more"

    def test_it_cannot_be_replaced_while_it_is_on(self):
        """Otherwise someone at an open laptop could put in their own phone."""
        member = make_member()
        turn_on(member)
        before = Login.objects.get(user=member.user).totp_secret

        assert api(member).post("/api/v1/me/second-step/").json()["code"] == "second_step_is_on"
        assert Login.objects.get(user=member.user).totp_secret == before

    def test_neither_secrets_nor_codes_are_readable_in_the_database(self):
        member = make_member()
        secret = api(member).post("/api/v1/me/second-step/").json()["secret"]
        codes = (
            api(member)
            .post("/api/v1/me/second-step/confirm/", {"code": code_of(member)})
            .json()["recovery_codes"]
        )
        row = str(Login.objects.filter(user=member.user).values().get())
        assert secret not in row
        assert not any(code in row or code.replace("-", "") in row for code in codes)

    def test_support_can_help_someone_who_lost_everything(self):
        member = make_member()
        turn_on(member)
        session = api(member)

        call_command("turn_off_second_step", member.email.upper(), stdout=StringIO())

        assert sign_in(member.email).status_code == 200
        assert session.get("/api/v1/me/").status_code == 401
        with pytest.raises(CommandError, match="no account"):
            call_command("turn_off_second_step", "nobody@example.com")

    def test_an_invitation_is_not_a_way_around_it(self):
        member = make_member(company=make_company("one"))
        turn_on(member)
        place = make_employee(email=member.email)
        Invitation.objects.create(
            company=place.company, employee=place, token_hash=digest("t"), expires_at=in_days(1)
        )
        url, body = "/api/v1/invitations/accept/", {"token": "t", "password": PASSWORD}

        assert api(None).post(url, body).json()["code"] == "code_needed"
        assert api(None).post(url, body | {"code": "000000"}).json()["code"] == "wrong_code"
        assert Login.objects.get(user=member.user).wrong_codes == 1
        assert api(None).post(url, body | {"code": code_of(member)}).status_code == 200


def test_an_api_key_cannot_touch_an_account():
    """Otherwise a key that may only read reports could lock its owner out."""
    owner = make_owner()
    key = api(owner).post("/api/v1/api-keys/", {"name": "Printer"}).json()["key"]
    program = api(None)
    program.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
    paths = ["password", "sign-out-everywhere", "second-step", "second-step/confirm"]
    paths += ["second-step/stop", "confirm-email"]

    for path in paths:
        assert program.post(f"/api/v1/me/{path}/", {}).status_code == 403
    assert program.get("/api/v1/me/login/").status_code == 403


@pytest.mark.usefixtures("emails_have_to_be_real")
class TestIsItReallyTheirEmail:
    """Someone could sign up with your address, and write to others as if they were you."""

    def sign_up(self, email="nadia@example.com"):
        body = {"company_name": "Nadia Films", "full_name": "Nadia", "password": PASSWORD}
        return api(None).post("/api/v1/signup/", body | {"email": email})

    def invite(self, client):
        body = {"full_name": "Rohan", "email": "rohan@example.com"}
        person = client.post("/api/v1/employees/", body).json()
        return client.post(f"/api/v1/employees/{person['employee_code']}/invite/")

    def test_nobody_is_invited_before_it_is_confirmed(self, mailoutbox):
        owner = client_of(self.sign_up())
        assert owner.get("/api/v1/me/").json()["has_to_confirm_email"] is True
        assert self.invite(owner).json()["code"] == "confirm_email_first"

        token = token_in(mailoutbox[0])
        assert mailoutbox[0].to == ["nadia@example.com"]
        confirmed = api(None).post("/api/v1/auth/confirm-email/", {"token": token})

        assert confirmed.status_code == 204
        assert owner.get("/api/v1/me/").json()["has_to_confirm_email"] is False
        assert owner.post("/api/v1/employees/EMP-002/invite/").status_code == 201

    def test_the_email_can_be_sent_again(self, mailoutbox):
        owner = client_of(self.sign_up())
        assert owner.post("/api/v1/me/confirm-email/").status_code == 202
        assert len(mailoutbox) == 2

    def test_choosing_a_password_by_email_confirms_it_too(self, mailoutbox):
        owner = self.sign_up()
        api(None).post("/api/v1/auth/forgot-password/", {"email": "nadia@example.com"})
        body = {"token": token_in(mailoutbox[1]), "password": NEW_PASSWORD}
        api(None).post("/api/v1/auth/reset-password/", body)

        # Whoever signed up with this address is out, and its real owner is in.
        assert client_of(owner).get("/api/v1/me/").status_code == 401
        me = client_of(sign_in("nadia@example.com", NEW_PASSWORD)).get("/api/v1/me/").json()
        assert me["has_to_confirm_email"] is False

    def test_a_stranger_cannot_lock_the_real_owner_out(self):
        owner = client_of(self.sign_up())
        assert owner.post("/api/v1/me/second-step/").json()["code"] == "confirm_email_first"

    @pytest.mark.parametrize("token", ["x", "W10:x:y", "a" * 400])
    def test_a_made_up_link_is_refused(self, token):
        answer = api(None).post("/api/v1/auth/confirm-email/", {"token": token})
        assert answer.json()["code"] == "confirm_link_not_valid"

    def test_joining_by_email_confirms_it(self, mailoutbox):
        manager = make_manager()
        owner = make_owner()
        accounts.mark_confirmed(owner.user)
        self.invite(api(manager))
        body = {"token": token_in(mailoutbox[0]), "password": PASSWORD}
        joined = api(None).post("/api/v1/invitations/accept/", body)
        assert client_of(joined).get("/api/v1/me/").json()["has_to_confirm_email"] is False

    def test_an_invitation_ends_when_the_address_changes(self, mailoutbox):
        """It went to the old one, and would prove that the new one is theirs."""
        accounts.mark_confirmed(make_owner().user)
        manager = api(make_manager())
        self.invite(manager)
        person = manager.get("/api/v1/employees/?search=Rohan").json()["results"][0]
        path = f"/api/v1/employees/{person['employee_code']}/"

        assert manager.patch(path, {"email": "victim@example.com"}).status_code == 200
        body = {"token": token_in(mailoutbox[0]), "password": PASSWORD}
        answer = api(None).post("/api/v1/invitations/accept/", body)

        assert answer.json()["code"] == "invitation_not_valid"
        assert not User.objects.filter(username="victim@example.com").exists()

    def test_a_shop_sends_nothing_until_then(self):
        company = make_company()
        owner = make_owner(company=company)
        assert accounts.may_send_emails(company) is False

        accounts.mark_confirmed(owner.user)

        assert accounts.may_send_emails(company) is True
        Company.objects.filter(pk=company.pk).update(erase_after=timezone.now())
        company.refresh_from_db()
        assert accounts.may_send_emails(company) is False


def test_people_from_before_are_not_asked(settings):
    """Nobody's emails stop because of an update, see migration 0009."""
    from importlib import import_module

    from django.apps import apps

    settings.CONFIRM_EMAILS = True
    owner = make_owner()
    assert accounts.may_send_emails(owner.company) is False

    import_module("companies.migrations.0009_login").confirm_the_ones_from_before(apps, None)

    assert accounts.may_send_emails(owner.company) is True
