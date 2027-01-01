from http import HTTPStatus

from common.errors import DomainError


class WrongCredentials(DomainError):
    status = HTTPStatus.UNAUTHORIZED
    code = "wrong_credentials"
    message = "That email and password don't match an account."


class CodeNeeded(DomainError):
    status = HTTPStatus.UNAUTHORIZED
    code = "code_needed"
    message = "Type the code from your authenticator app."


class WrongCode(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "wrong_code"
    message = "That code is wrong or too old. Wait for the next one."


class TooManyWrongCodes(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "too_many_wrong_codes"
    message = "There were too many wrong codes. Choose a new password, and then sign in with it."


class WrongPassword(DomainError):
    status = HTTPStatus.FORBIDDEN
    code = "wrong_password"
    message = "That isn't your password."


class NoPassword(DomainError):
    code = "no_password"
    message = "People in a demo company don't have a password."


class ResetLinkNotValid(DomainError):
    status = HTTPStatus.GONE
    code = "reset_link_not_valid"
    message = "This link was used or is too old. Ask for a new one."


class ConfirmLinkNotValid(DomainError):
    status = HTTPStatus.GONE
    code = "confirm_link_not_valid"
    message = "This link is too old. Ask for a new one on your account page."


class SecondStepIsOn(DomainError):
    code = "second_step_is_on"
    message = "Your account already has a second step."


class ConfirmEmailFirst(DomainError):
    code = "confirm_email_first"
    message = "Confirm your own email first. We sent you a link for that."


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
