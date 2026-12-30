from http import HTTPStatus

from common.errors import DomainError


class WrongCredentials(DomainError):
    status = HTTPStatus.UNAUTHORIZED
    code = "wrong_credentials"
    message = "That email and password don't match an account."


class NoCompany(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "no_company"
    message = "Your account doesn't belong to this company."


class EmailTaken(DomainError):
    code = "email_taken"
    message = "There's already an account with this email. Sign in instead."


class AlreadyInCompany(DomainError):
    code = "already_in_company"
    message = "Someone in this company already uses this email or code."


class InvitationNotValid(DomainError):
    status = HTTPStatus.GONE
    code = "invitation_not_valid"
    message = "This invitation was used or has expired. Ask for a new one."


class PhoneLinkNotValid(DomainError):
    status = HTTPStatus.GONE
    code = "phone_link_not_valid"
    message = "This code was used or is too old. Show a new one on your computer."


class NoEmailsFromDemos(DomainError):
    code = "no_emails_from_demos"
    message = "Demo companies don't send emails, so nobody can be invited here."


class AlreadyJoined(DomainError):
    code = "already_joined"
    message = "This person can already sign in."


class LastOwner(DomainError):
    code = "last_owner"
    message = "A company needs at least one owner. Make someone else an owner first."


class OwnersOnly(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "owners_only"
    message = "Only an owner can change roles, or change another owner."


class TooManyPermissions(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "too_many_permissions"
    message = "An API key can't allow more than you can do yourself."
