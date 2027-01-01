from http import HTTPStatus

from common.errors import DomainError


class AssistantIsOff(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "assistant_is_off"
    message = "Your company doesn't use the assistant. An owner can switch it on in the settings."


class StillAnswering(DomainError):
    code = "still_answering"
    message = "The last question isn't answered yet. Wait for it, or stop it."


class NothingLeft(DomainError):
    status = HTTPStatus.TOO_MANY_REQUESTS
    code = "assistant_used_up"
    message = "Your company has used up what the assistant may cost this month."


class AlreadyDecided(DomainError):
    code = "already_decided"
    message = "You have already decided about this."
