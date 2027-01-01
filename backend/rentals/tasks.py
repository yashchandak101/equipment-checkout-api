import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from celery import shared_task
from django.utils import timezone

from companies.tenancy import for_all_companies
from money.models import Payment, PracticeOrder, Provider
from money.providers.practice import webhook_for

from . import identity, mail, payments, services
from .models import Rental

logger = logging.getLogger(__name__)


@shared_task
def check_payments() -> None:
    """Asks about payments that should have arrived by now."""
    now = timezone.now()
    with for_all_companies():
        open_ones = Payment.objects.filter(
            status=Payment.Status.PENDING,
            created_at__range=(now - timedelta(days=1), now - timedelta(minutes=2)),
        )
        for payment in open_ones.order_by("created_at")[:500]:
            payments.ask_provider(payment)


@shared_task
def release_unpaid() -> None:
    """Gives items back to the shop when nobody paid for them. Asks the provider first."""
    with for_all_companies():
        late = Rental.objects.filter(
            status=Rental.Status.HELD, held_until__lte=timezone.now()
        ).prefetch_related("payments")
        released = 0
        for rental in late.order_by("held_until")[:200]:
            for payment in rental.payments.all():
                if payment.status == Payment.Status.PENDING:
                    payments.ask_provider(payment)
            released += services.give_up_waiting(rental.pk)
        never_came = Rental.objects.filter(
            status=Rental.Status.CONFIRMED, ends_at__lte=timezone.now()
        )
        for rental in never_came.order_by("ends_at")[:200]:
            services.cancel(rental.pk)
    if released:
        logger.info("unpaid rentals released", extra={"released": released})


@shared_task
def remind_customers() -> None:
    """The evening before everything has to be back, in the company's own time zone."""
    now = timezone.now()
    with for_all_companies():
        ending = Rental.objects.select_related("customer", "company").filter(
            status=Rental.Status.OUT,
            reminded_at=None,
            ends_at__range=(now, now + timedelta(hours=36)),
        )
        for rental in ending[:500]:
            local = now.astimezone(ZoneInfo(rental.company.timezone))
            if local.date() != rental.last_day - timedelta(days=1) or local.hour < 16:
                continue
            # First the note, so that a crash means no reminder and not two.
            if Rental.objects.filter(pk=rental.pk, reminded_at=None).update(reminded_at=now):
                mail.reminder(rental)


@shared_task
def tell_who_is_late() -> None:
    """Once, on the morning after. From then on, someone at the shop has to talk to them."""
    now = timezone.now()
    with for_all_companies():
        late = Rental.objects.select_related("customer", "company").filter(
            status=Rental.Status.OUT,
            told_late_at=None,
            ends_at__range=(now - timedelta(days=3), now),
        )
        for rental in late[:500]:
            local = now.astimezone(ZoneInfo(rental.company.timezone))
            if local.date() == rental.last_day or not 9 <= local.hour < 20:
                continue
            if Rental.objects.filter(pk=rental.pk, told_late_at=None).update(told_late_at=now):
                mail.late(rental)


@shared_task
def practice_webhook(order_number: str) -> None:
    """The practice bank's message, which arrives a few seconds after someone paid."""
    with for_all_companies():
        order = PracticeOrder.objects.get(order_number=order_number)
        body, headers = webhook_for(order)
        payments.accept_webhook(order.company_id, Provider.PRACTICE, body, headers)


@shared_task
def forget_old_ids() -> None:
    with for_all_companies():
        forgotten = identity.forget_old_photos()
    if forgotten:
        logger.info("photos of IDs erased", extra={"erased": forgotten})
