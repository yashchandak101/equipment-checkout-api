"""What we need from a payment provider, whichever one it is."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from money.models import Payment, Refund


class ProviderError(Exception):
    """The provider didn't do it. `can_retry` says whether asking again could help."""

    def __init__(self, message: str, *, can_retry: bool) -> None:
        super().__init__(message)
        self.can_retry = can_retry


class InvalidSignature(Exception):
    """This message doesn't come from the provider."""


@dataclass(frozen=True)
class Paid:
    order_number: str
    payment_number: str
    amount: int


@dataclass(frozen=True)
class ReportLine:
    """A payment that came in, or a refund that went out."""

    number: str
    amount: int
    is_refund: bool = False


@dataclass(frozen=True)
class ReportedPayout:
    number: str
    paid_on: date
    amount: int
    charges: int
    lines: list[ReportLine] = field(default_factory=list)


class ProviderApi(Protocol):
    def open_order(self, reference: str, amount: int) -> str:
        """Announces a payment, and gets the provider's number for it."""

    def checkout_details(self, payment: Payment) -> dict[str, Any]:
        """What the customer's browser needs to pay."""

    def check_proof(self, payment: Payment, proof: Mapping[str, str]) -> str:
        """The browser says that it paid. Gives back the payment number, if that's true."""

    def read_webhook(self, body: bytes, headers: Mapping[str, str]) -> Paid | None:
        """A message from the provider. None if it's about something else."""

    def look_up(self, payment: Payment) -> Paid | None:
        """Asks whether someone paid. For when the message got lost."""

    def refund(self, refund: Refund) -> str:
        """Pays back. Doing it twice for the same refund only pays once."""

    def payouts_on(self, day: date) -> list[ReportedPayout]:
        """What the provider sent to the bank on this day."""
