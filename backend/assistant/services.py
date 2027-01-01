from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from common.errors import DomainError
from common.queue import wake
from companies.access import Access
from companies.models import Company

from .exceptions import AlreadyDecided, AssistantIsOff, NothingLeft, StillAnswering
from .metrics import PROPOSALS
from .models import Conversation, Proposal, Turn
from .tools import CannotUse, Work, prepare

KEEP_FOR = timedelta(days=30)
# After this long, the same button could mean something else. Someone may have returned the item,
# and someone else may have it now.
DECIDE_WITHIN = timedelta(hours=1)
GIVE_UP_AFTER = timedelta(minutes=15)


def ask(access: Access, question: str, conversation: Conversation | None) -> Turn:
    company = access.person.company
    if not company.uses_assistant:
        raise AssistantIsOff()
    if tokens_this_month(company) >= tokens_allowed(company):
        raise NothingLeft()
    with transaction.atomic():
        if conversation is None:
            conversation = Conversation.objects.create(
                company=company, person=access.person, title=title_of(question)
            )
        else:
            # Two questions at once would answer each other.
            Conversation.objects.select_for_update().get(pk=conversation.pk)
            if conversation.turns.filter(status__in=Turn.UNFINISHED).exists():
                raise StillAnswering()
            conversation.last_at = timezone.now()
            conversation.save(update_fields=["last_at"])
        turn = Turn.objects.create(company=company, conversation=conversation, question=question)
        transaction.on_commit(lambda: wake("assistant.tasks.answer_turn", str(turn.pk)))
    return turn


def title_of(question: str) -> str:
    words = " ".join(question.split())
    return words if len(words) <= 80 else f"{words[:80].rsplit(' ', 1)[0]} …"


def tokens_allowed(company: Company) -> int:
    allowed = settings.ASSISTANT_TOKENS_PER_MONTH
    # Anyone can open a demo, so it gets a small part.
    return allowed // 20 if company.erase_after else allowed


def tokens_this_month(company: Company) -> int:
    now = timezone.now().astimezone(ZoneInfo(company.timezone))
    first_day = datetime(now.year, now.month, 1, tzinfo=now.tzinfo)
    turns = Turn.objects.filter(company=company, created_at__gte=first_day)
    return turns.aggregate(total=Sum(F("tokens_in") + F("tokens_out")))["total"] or 0


def stop(turn: Turn) -> None:
    """The worker notices it the next time it saves something."""
    Turn.objects.filter(pk=turn.pk, status__in=Turn.UNFINISHED).update(
        status=Turn.Status.STOPPED, finished_at=timezone.now()
    )
    turn.refresh_from_db()


@transaction.atomic
def decide(access: Access, proposal_id: UUID, *, wanted: bool) -> Proposal:
    """Someone pressed a button. What they may do is checked now, and not when it was prepared."""
    proposal = Proposal.objects.select_for_update().get(pk=proposal_id)
    if proposal.status != Proposal.Status.OPEN:
        raise AlreadyDecided()
    proposal.decided_at = timezone.now()
    if not wanted:
        proposal.status = Proposal.Status.REFUSED
    elif proposal.created_at < proposal.decided_at - DECIDE_WITHIN:
        proposal.status = Proposal.Status.FAILED
        proposal.result = "That was a while ago, and things may have changed. Ask again."
    else:
        try:
            tool, values = prepare(access, proposal.tool, proposal.arguments)
            with transaction.atomic():
                proposal.result = tool.run(Work(access), values)
            proposal.status = Proposal.Status.DONE
        except (DomainError, CannotUse) as refusal:
            proposal.status, proposal.result = Proposal.Status.FAILED, str(refusal)
    proposal.save(update_fields=["status", "result", "decided_at"])
    PROPOSALS.labels(proposal.status.lower()).inc()
    return proposal


def forget_old() -> int:
    """People write things to an assistant that they wouldn't write in a form."""
    old = Conversation.objects.filter(last_at__lt=timezone.now() - KEEP_FOR)
    numbers = list(old.values_list("pk", flat=True)[:500])
    Conversation.objects.filter(pk__in=numbers).delete()
    return len(numbers)


def give_up_on_old() -> None:
    """Nobody is waiting for these any more."""
    Turn.objects.filter(
        status__in=Turn.UNFINISHED, created_at__lt=timezone.now() - GIVE_UP_AFTER
    ).update(status=Turn.Status.FAILED, finished_at=timezone.now())
