"""A bank for practice. It behaves like a real provider, but no money moves.

It keeps its own books, signs what it says, and can lose a message on purpose. So a demo, and
the tests, go through the same steps as real money: the browser's proof, a webhook that comes
twice or never, refunds, and a payout that has to agree with our books.
"""

import hashlib
import hmac
import json
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from django.conf import settings

from common import clock
from money.models import Payment, PracticeOrder, PracticeRefund, Refund

from .base import InvalidSignature, Paid, ProviderError, ReportedPayout, ReportLine

CHARGE_PERCENT = 2
SIGNATURE = "X-Practice-Signature"


def sign(message: str | bytes) -> str:
    raw = message.encode() if isinstance(message, str) else message
    key = f"practice-bank:{settings.SECRET_KEY}".encode()
    return hmac.new(key, raw, hashlib.sha256).hexdigest()


class PracticeBank:
    def __init__(self, company_id: int) -> None:
        self.orders = PracticeOrder.objects.filter(company_id=company_id)
        self.company_id = company_id

    def open_order(self, reference: str, amount: int) -> str:
        return PracticeOrder.objects.create(
            company_id=self.company_id, order_number=f"order_{uuid.uuid4().hex[:14]}", amount=amount
        ).order_number

    def checkout_details(self, payment: Payment) -> dict[str, Any]:
        return {"order_id": payment.order_number, "amount": payment.amount, "currency": "INR"}

    def check_proof(self, payment: Payment, proof: Mapping[str, str]) -> str:
        number = proof.get("payment_number", "")
        expected = sign(f"{payment.order_number}|{number}")
        if not number or not hmac.compare_digest(expected, proof.get("signature", "")):
            raise InvalidSignature
        return number

    def read_webhook(self, body: bytes, headers: Mapping[str, str]) -> Paid | None:
        if not hmac.compare_digest(sign(body), headers.get(SIGNATURE, "")):
            raise InvalidSignature
        message = json.loads(body)
        return Paid(**message["payment"]) if message["event"] == "payment.captured" else None

    def look_up(self, payment: Payment) -> Paid | None:
        order = self.orders.filter(
            order_number=payment.order_number, status=PracticeOrder.Status.PAID
        ).first()
        return Paid(order.order_number, order.payment_number, order.amount) if order else None

    def refund(self, refund: Refund) -> str:
        order = self.orders.get(payment_number=refund.payment.payment_number)
        given = sum(order.refunds.exclude(key=str(refund.pk)).values_list("amount", flat=True))
        if given + refund.amount > order.amount:
            raise ProviderError("This is more than was paid.", can_retry=False)
        return PracticeRefund.objects.get_or_create(
            key=str(refund.pk),
            defaults={
                "company_id": self.company_id,
                "order": order,
                "refund_number": f"rfnd_{uuid.uuid4().hex[:14]}",
                "amount": refund.amount,
                "created_at": clock.now(),
            },
        )[0].refund_number

    def payouts_on(self, day: date) -> list[ReportedPayout]:
        """Everything of the day before, in one payout."""
        start = datetime.combine(day - timedelta(days=1), time(), UTC)
        end = start + timedelta(days=1)
        paid = self.orders.filter(paid_at__gte=start, paid_at__lt=end)
        refunds = PracticeRefund.objects.filter(
            company_id=self.company_id, created_at__gte=start, created_at__lt=end
        )
        lines = [ReportLine(order.payment_number, order.amount) for order in paid]
        charges = sum(line.amount * CHARGE_PERCENT // 100 for line in lines)
        lines += [ReportLine(refund.refund_number, refund.amount, True) for refund in refunds]
        if not lines:
            return []
        gross = sum(-line.amount if line.is_refund else line.amount for line in lines)
        number = f"setl_{self.company_id}_{day:%Y%m%d}"
        return [ReportedPayout(number, day, gross - charges, charges, lines)]


def pay(order: PracticeOrder) -> dict[str, str]:
    """Someone presses "Pay" on the practice bank's page. Gives back the browser's proof."""
    if order.status != PracticeOrder.Status.PAID:
        order.status = PracticeOrder.Status.PAID
        order.payment_number = f"pay_{uuid.uuid4().hex[:14]}"
        order.paid_at = clock.now()
        order.save(update_fields=["status", "payment_number", "paid_at"])
    return {
        "payment_number": order.payment_number,
        "signature": sign(f"{order.order_number}|{order.payment_number}"),
    }


def webhook_for(order: PracticeOrder) -> tuple[bytes, dict[str, str]]:
    payment = {
        "order_number": order.order_number,
        "payment_number": order.payment_number,
        "amount": order.amount,
    }
    body = json.dumps({"event": "payment.captured", "payment": payment}).encode()
    return body, {SIGNATURE: sign(body)}
