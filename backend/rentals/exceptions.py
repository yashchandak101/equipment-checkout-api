from http import HTTPStatus

from common.errors import DomainError


class ShopIsClosed(DomainError):
    status = HTTPStatus.NOT_FOUND
    code = "shop_is_closed"
    message = "This shop isn't open."


class InvalidDays(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "invalid_days"


class NotEnoughLeft(DomainError):
    code = "not_enough_left"


class TooManyHolds(DomainError):
    status = HTTPStatus.TOO_MANY_REQUESTS
    code = "too_many_holds"
    message = "You have unpaid rentals already. Pay for one of them, or wait 15 minutes."


class WrongStatus(DomainError):
    code = "wrong_status"


class WrongItems(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "wrong_items"


class KeptForSomeoneElse(DomainError):
    code = "kept_for_someone_else"


class AskTheShop(DomainError):
    """They can't know why. Maybe it's about someone else with the same number."""

    status = HTTPStatus.FORBIDDEN
    code = "ask_the_shop"
    message = "This shop can't take your order online. Please call them."


class SignatureNeeded(DomainError):
    code = "signature_needed"
    message = "They haven't signed the agreement for exactly these items yet."


class AgreementChanged(DomainError):
    code = "agreement_changed"
    message = "The agreement has changed in the meantime. Please read it again before you sign."


class IdNeeded(DomainError):
    code = "id_needed"
    message = "Nobody has looked at this customer's ID yet."


class CustomerBlocked(DomainError):
    code = "customer_blocked"


class CustomerKnown(DomainError):
    code = "customer_known"
    message = "Another customer has this phone number and email already."


class TooMuch(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "too_much"


class NotPaidYet(DomainError):
    code = "not_paid_yet"


class CannotUndo(DomainError):
    code = "cannot_undo"
    message = "Only a payment that was taken by hand can be undone."


class PaidBackAlready(DomainError):
    code = "paid_back_already"
    message = "Someone paid this back already."


class NothingToPay(DomainError):
    code = "nothing_to_pay"
    message = "There's nothing left to pay."
