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


class NothingToPay(DomainError):
    code = "nothing_to_pay"
    message = "There's nothing left to pay."
