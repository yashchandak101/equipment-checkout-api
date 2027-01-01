from typing import Any

from django.conf import settings
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.idempotency import IDEMPOTENCY_KEY, idempotent
from common.pagination import CursorPages
from common.sealing import seal
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.models import Company
from companies.roles import Can

from . import books, cash
from .models import (
    Account,
    CashChange,
    Entry,
    Mismatch,
    PaymentAccount,
    Payout,
    Provider,
    Refund,
)
from .serializers import (
    CashBoxSerializer,
    CashChangeSerializer,
    CashMoveInput,
    CountInput,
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
        by_hand = refunds.filter(status__in=[Refund.Status.BY_HAND, Refund.Status.FAILED])
        amounts = books.balances(company_id)
        data = {
            "balances": [
                {"account": account, "name": account.label, "amount": amounts[account]}
                for account in Account
            ],
            "to_give_back": by_hand.select_related("payment__rental__customer").order_by("pk")[:50],
            "refunds_waiting": refunds.filter(status=Refund.Status.PENDING).count(),
            "refunds_failed": refunds.filter(status=Refund.Status.FAILED).count(),
            "mismatches": Mismatch.objects.filter(company_id=company_id, solved_at=None).count(),
        }
        return Response(MoneySerializer(data).data)


class CashBoxView(APIView):
    permission_classes = [requires(Can.MANAGE_RENTALS)]

    @extend_schema(responses=CashBoxSerializer)
    def get(self, request: Request) -> Response:
        """What should be in the cash box, and why. And what customers paid today."""
        return Response(CashBoxSerializer(cash.overview(access_of(request).person.company)).data)


class CashCountView(APIView):
    permission_classes = [requires(Can.MANAGE_RENTALS)]

    @extend_schema(
        request=CountInput,
        responses={201: CashChangeSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @idempotent
    def post(self, request: Request) -> Response:
        """You counted it. If something is missing, the books say so from now on."""
        access = access_of(request)
        change = cash.count(access.company_id, **valid(CountInput, request), by=access.person)
        return Response(CashChangeSerializer(change).data, status=status.HTTP_201_CREATED)


class CashMoveView(APIView):
    permission_classes = [requires(Can.MANAGE_RENTALS)]

    @extend_schema(
        request=CashMoveInput,
        responses={201: CashChangeSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @idempotent
    def post(self, request: Request) -> Response:
        """Takes cash out without a customer, such as to the bank, or puts some in."""
        access = access_of(request)
        change = cash.move(access.company_id, **valid(CashMoveInput, request), by=access.person)
        return Response(CashChangeSerializer(change).data, status=status.HTTP_201_CREATED)


class ForManagers(CompanyScoped, mixins.ListModelMixin, viewsets.GenericViewSet[Any]):
    permission_classes = [requires(Can.MANAGE_RENTALS)]
    pagination_class = CursorPages
    cursor_ordering: tuple[str, ...] = ("-id",)


class EntryViewSet(ForManagers):
    queryset = Entry.objects.select_related("rental").prefetch_related("postings")
    serializer_class = EntrySerializer


class CashChangeViewSet(ForManagers):
    """Who counted the cash, and who took some of it."""

    queryset = CashChange.objects.select_related("by")
    serializer_class = CashChangeSerializer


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
