from typing import Any

from django.conf import settings
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.pagination import CursorPages
from common.sealing import seal
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.models import Company
from companies.roles import Can

from . import books
from .models import Account, Entry, Mismatch, PaymentAccount, Payout, Provider, Refund
from .serializers import (
    EntrySerializer,
    MismatchSerializer,
    MoneySerializer,
    PaymentAccountInput,
    PaymentAccountSerializer,
    PayoutSerializer,
)


class MoneyView(APIView):
    permission_classes = [requires(Can.MANAGE_RENTALS)]

    @extend_schema(responses=MoneySerializer)
    def get(self, request: Request) -> Response:
        """Where the money is, and what needs someone to look at it."""
        company_id = access_of(request).company_id
        refunds = Refund.objects.filter(company_id=company_id)
        amounts = books.balances(company_id)
        data = {
            "balances": [
                {"account": account, "name": account.label, "amount": amounts[account]}
                for account in Account
            ],
            "refunds_waiting": refunds.filter(status=Refund.Status.PENDING).count(),
            "refunds_failed": refunds.filter(status=Refund.Status.FAILED).count(),
            "mismatches": Mismatch.objects.filter(company_id=company_id, solved_at=None).count(),
        }
        return Response(MoneySerializer(data).data)


class ForManagers(CompanyScoped, mixins.ListModelMixin, viewsets.GenericViewSet[Any]):
    permission_classes = [requires(Can.MANAGE_RENTALS)]
    pagination_class = CursorPages
    cursor_ordering: tuple[str, ...] = ("-id",)


class EntryViewSet(ForManagers):
    queryset = Entry.objects.select_related("rental").prefetch_related("postings")
    serializer_class = EntrySerializer


class PayoutViewSet(ForManagers):
    queryset = Payout.objects.all()
    serializer_class = PayoutSerializer


class MismatchViewSet(ForManagers):
    queryset = Mismatch.objects.all()
    serializer_class = MismatchSerializer

    @extend_schema(request=None, responses=MismatchSerializer)
    @action(detail=True, methods=["post"], pagination_class=None)
    def solve(self, request: Request, pk: str) -> Response:
        """Someone looked at it, and it's in order now."""
        mismatch = self.get_object()
        if mismatch.solved_at is None:
            mismatch.solved_at = timezone.now()
            mismatch.save(update_fields=["solved_at"])
        return Response(MismatchSerializer(mismatch).data)


class PaymentAccountView(APIView):
    """The company's own account at the payment provider. Its secrets are never shown again."""

    permission_classes = [requires(Can.MANAGE_COMPANY)]

    def answer(self, company: Company) -> Response:
        account = PaymentAccount.objects.filter(company=company).first()
        path = f"/api/v1/payment-webhooks/{company.slug}/{Provider.RAZORPAY}/"
        data = {
            "is_connected": account is not None,
            "key_id": account.key_id if account else "",
            "webhook_url": f"{settings.PUBLIC_API_URL}{path}",
        }
        return Response(PaymentAccountSerializer(data).data)

    @extend_schema(responses=PaymentAccountSerializer)
    def get(self, request: Request) -> Response:
        return self.answer(access_of(request).person.company)

    @extend_schema(request=PaymentAccountInput, responses=PaymentAccountSerializer)
    def put(self, request: Request) -> Response:
        data = valid(PaymentAccountInput, request)
        company = access_of(request).person.company
        PaymentAccount.objects.update_or_create(
            company=company,
            defaults={
                "provider": Provider.RAZORPAY,
                "key_id": data["key_id"],
                "key_secret": seal(data["key_secret"]),
                "webhook_secret": seal(data["webhook_secret"]),
                "connected_at": timezone.now(),
            },
        )
        return self.answer(company)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request: Request) -> Response:
        PaymentAccount.objects.filter(company=access_of(request).person.company).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
