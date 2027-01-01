from http import HTTPStatus

from common.errors import DomainError


class CannotBePaidYet(DomainError):
    code = "cannot_be_paid_yet"
    message = "This company can't take payments yet."


class CashChanged(DomainError):
    """Someone paid while it was being counted, so the difference would be a wrong one."""

    code = "cash_changed"
    message = "Money went in or out while you counted. Please check the amount again."


class NotEnoughCash(DomainError):
    code = "not_enough_cash"


class ProviderUnavailable(DomainError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "provider_unavailable"
    message = "The payment service doesn't answer right now. Please try again in a minute."


class NotFromTheProvider(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "invalid_signature"
    message = "This doesn't come from the payment provider."
