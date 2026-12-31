"""The three ways in which we hear that someone paid.

1. Their browser comes back from the provider with a proof.
2. The provider sends a webhook.
3. We ask, because neither of those arrived.

They come in any order, more than once, or not at all. All of them end in
`services.payment_arrived`, which only counts a payment once.
"""

import logging
from collections.abc import Mapping

from django.http import Http404

from money import exceptions
from money.models import Payment, Provider
from money.providers import InvalidSignature, Paid, ProviderError, provider_of

from . import services

logger = logging.getLogger(__name__)


def accept_proof(payment: Payment, proof: Mapping[str, str]) -> None:
    try:
        number = provider_of(payment.company_id, payment.provider).check_proof(payment, proof)
    except InvalidSignature as error:
        raise exceptions.NotFromTheProvider() from error
    except ProviderError as error:
        raise exceptions.ProviderUnavailable() from error
    services.payment_arrived(payment, number)


def accept_webhook(company_id: int, provider: str, body: bytes, headers: Mapping[str, str]) -> None:
    if provider not in Provider.values:
        raise Http404
    try:
        paid = provider_of(company_id, provider).read_webhook(body, headers)
    except InvalidSignature as error:
        raise exceptions.NotFromTheProvider() from error
    except ProviderError as error:
        raise Http404 from error  # This company has no account there.
    if paid:
        note(company_id, provider, paid)


def note(company_id: int, provider: str, paid: Paid) -> None:
    payment = Payment.objects.filter(
        company_id=company_id, provider=provider, order_number=paid.order_number
    ).first()
    if payment is None:
        return  # Companies also use their account for other things than Kitroom.
    if payment.amount != paid.amount:
        logger.error("someone paid another amount", extra={"payment_id": str(payment.pk)})
        return
    services.payment_arrived(payment, paid.payment_number)


def ask_provider(payment: Payment) -> None:
    try:
        paid = provider_of(payment.company_id, payment.provider).look_up(payment)
    except ProviderError as error:
        logger.warning("couldn't ask about a payment", extra={"error": str(error)})
        return
    if paid:
        note(payment.company_id, payment.provider, paid)
