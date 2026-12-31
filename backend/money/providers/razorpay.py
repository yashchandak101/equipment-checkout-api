"""Razorpay, https://razorpay.com/docs/api.

Every company connects its own account. The keys decide whether it's test mode or real money.
"""

import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import date
from typing import Any

import urllib3

from common.sealing import unseal
from money.models import Payment, PaymentAccount, Refund

from .base import InvalidSignature, Paid, ProviderError, ReportedPayout, ReportLine

API = "https://api.razorpay.com/v1"
PAGE = 100
http = urllib3.PoolManager(timeout=urllib3.Timeout(connect=3, read=10), retries=False)


def signature(message: str | bytes, secret: str) -> str:
    raw = message.encode() if isinstance(message, str) else message
    return hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


class Razorpay:
    def __init__(self, account: PaymentAccount) -> None:
        self.key_id = account.key_id
        self.key_secret = unseal(account.key_secret)
        self.webhook_secret = unseal(account.webhook_secret)

    def call(self, method: str, path: str, body: Any = None, **headers: str) -> dict[str, Any]:
        headers |= urllib3.make_headers(basic_auth=f"{self.key_id}:{self.key_secret}")
        try:
            answer = http.request(method, f"{API}{path}", json=body, headers=headers)
        except urllib3.exceptions.HTTPError as error:
            raise ProviderError("Razorpay can't be reached.", can_retry=True) from error
        if answer.status >= 400:
            can_retry = answer.status in (408, 409, 429) or answer.status >= 500
            raise ProviderError(describe(answer), can_retry=can_retry)
        return answer.json()

    def open_order(self, reference: str, amount: int) -> str:
        order = {"amount": amount, "currency": "INR", "receipt": reference}
        return self.call("POST", "/orders", order)["id"]

    def checkout_details(self, payment: Payment) -> dict[str, Any]:
        return {
            "key": self.key_id,
            "order_id": payment.order_number,
            "amount": payment.amount,
            "currency": "INR",
        }

    def check_proof(self, payment: Payment, proof: Mapping[str, str]) -> str:
        number = proof.get("payment_number", "")
        # The order number has to be ours, not the browser's. Otherwise someone could pay for a
        # cheap rental and use that proof for an expensive one.
        expected = signature(f"{payment.order_number}|{number}", self.key_secret)
        if not number or not hmac.compare_digest(expected, proof.get("signature", "")):
            raise InvalidSignature
        return number

    def read_webhook(self, body: bytes, headers: Mapping[str, str]) -> Paid | None:
        expected = signature(body, self.webhook_secret)
        if not hmac.compare_digest(expected, headers.get("X-Razorpay-Signature", "")):
            raise InvalidSignature
        message = json.loads(body)
        if message.get("event") not in ("payment.captured", "order.paid"):
            return None
        return as_paid(message["payload"]["payment"]["entity"])

    def look_up(self, payment: Payment) -> Paid | None:
        found = self.call("GET", f"/orders/{payment.order_number}/payments")["items"]
        captured = [item for item in found if item["status"] == "captured"]
        return as_paid(captured[0]) if captured else None

    def refund(self, refund: Refund) -> str:
        answer = self.call(
            "POST",
            f"/payments/{refund.payment.payment_number}/refund",
            {"amount": refund.amount},
            **{"X-Refund-Idempotency": str(refund.pk)},
        )
        return answer["id"]

    def payouts_on(self, day: date) -> list[ReportedPayout]:
        rows: list[dict[str, Any]] = []
        while True:
            query = f"year={day.year}&month={day.month}&day={day.day}"
            page = self.call(
                "GET", f"/settlements/recon/combined?{query}&count={PAGE}&skip={len(rows)}"
            )["items"]
            rows += page
            if len(page) < PAGE:
                break
        payouts: list[ReportedPayout] = []
        for number in dict.fromkeys(row["settlement_id"] for row in rows):
            mine = [row for row in rows if row["settlement_id"] == number]
            payouts.append(
                ReportedPayout(
                    number=number,
                    paid_on=day,
                    amount=sum(row["credit"] - row["debit"] for row in mine),
                    charges=sum(row["fee"] for row in mine if row["type"] == "payment"),
                    lines=[
                        ReportLine(row["entity_id"], row["amount"], row["type"] == "refund")
                        for row in mine
                        if row["type"] in ("payment", "refund")
                    ],
                )
            )
        return payouts


def as_paid(entity: dict[str, Any]) -> Paid:
    return Paid(entity["order_id"], entity["id"], entity["amount"])


def describe(answer: urllib3.BaseHTTPResponse) -> str:
    try:
        return f"Razorpay said: {answer.json()['error']['description']}"
    except ValueError, KeyError, TypeError:
        return f"Razorpay answered with status {answer.status}."
