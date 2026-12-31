from http import HTTPStatus

from common.errors import DomainError


class NoTracking(DomainError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_tracking"
    message = "This installation doesn't have what trackers need."


class AlreadyTracked(DomainError):
    code = "already_tracked"
    message = "This item has a tracker already. Switch that one off first."
