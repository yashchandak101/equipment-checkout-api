from http import HTTPStatus

from common.errors import DomainError


class NotFound(DomainError):
    status = HTTPStatus.NOT_FOUND
    code = "not_found"


class StillInUse(DomainError):
    code = "still_in_use"
    message = "Some equipment still uses this. Change that equipment first."


class NotAllowed(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "not_allowed"


class NameTaken(DomainError):
    code = "name_taken"
    message = "You have one with this name already."


class InvalidPeriod(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "invalid_period"


class BelongsToRental(DomainError):
    code = "belongs_to_rental"
    message = "A customer has rented this item. Cancel the rental instead."


class TooLongAgo(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "too_long_ago"
    message = "This happened too long ago to be added now. Ask a manager to sort it out."


class EmployeeInactive(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "employee_inactive"
    message = "This employee is no longer active."


class AssetTagTaken(DomainError):
    code = "asset_tag_taken"
    message = "Another item already has this tag."


class AssetUnavailable(DomainError):
    code = "asset_unavailable"
    message = "This item isn't available right now."


class AssetReserved(DomainError):
    code = "asset_reserved"


class CheckoutLimitReached(DomainError):
    code = "checkout_limit_reached"


class AlreadyReturned(DomainError):
    code = "already_returned"
    message = "This check-out has already been returned."


class UnknownPart(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "unknown_part"


class NotInMaintenance(DomainError):
    code = "not_in_maintenance"
    message = "This item isn't being repaired."


class ReservationClash(DomainError):
    code = "reservation_clash"
    message = "Someone else has this item for part of that time."


class ReservationLimitReached(DomainError):
    code = "reservation_limit_reached"


class ReservationClosed(DomainError):
    code = "reservation_closed"
    message = "This reservation is no longer active."
