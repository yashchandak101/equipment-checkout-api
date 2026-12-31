from http import HTTPStatus

from common.errors import DomainError


class CannotBePaidYet(DomainError):
    code = "cannot_be_paid_yet"
    message = "This company can't take payments yet."


class ProviderUnavailable(DomainError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "provider_unavailable"
    message = "The payment service doesn't answer right now. Please try again in a minute."


class NotFromTheProvider(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "invalid_signature"
    message = "This doesn't come from the payment provider."
