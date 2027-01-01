"""The people who rent, for the company's own people. Customers themselves never see these."""

from typing import Any

import django_filters
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.request import Request
from rest_framework.response import Response

from common.errors import REFUSAL
from common.pagination import CursorPages
from common.views import CompanyScoped
from companies.access import requires
from companies.roles import Can

from .exceptions import CustomerKnown
from .models import Customer, Rental, last_digits
from .serializers import CustomerSerializer, KnownCustomerSerializer

Status = Rental.Status
PICKED_UP = Q(rentals__status__in=[Status.OUT, Status.BACK, Status.CLOSED])


class CustomerFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method="find", help_text="A name, an email, or a phone number in any form."
    )

    class Meta:
        model = Customer
        fields = ["is_blocked"]

    def find(self, customers: QuerySet[Customer], name: str, words: str) -> QuerySet[Customer]:
        digits = last_digits(words)
        if digits and not any(letter.isalpha() for letter in words):
            return customers.filter(phone_digits__contains=digits)
        for word in words.split():
            customers = customers.filter(Q(full_name__icontains=word) | Q(email__icontains=word))
        return customers


class CustomerViewSet(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Customer],
):
    """Everyone who rented from you, online or at the counter."""

    queryset = Customer.objects.all()
    serializer_class = KnownCustomerSerializer
    permission_classes = [requires(Can.MANAGE_RENTALS)]
    filterset_class = CustomerFilter
    pagination_class = CursorPages
    cursor_ordering = ("full_name", "id")

    def get_queryset(self) -> QuerySet[Customer]:
        return (
            super()
            .get_queryset()
            .annotate(
                rental_count=Count("rentals", filter=PICKED_UP),
                late_count=Count("rentals", filter=Q(rentals__late_fee__gt=0)),
                last_rented_on=Max("rentals__first_day", filter=PICKED_UP),
            )
        )

    @extend_schema(
        request=CustomerSerializer, responses={200: KnownCustomerSerializer, 409: REFUSAL}
    )
    def partial_update(self, request: Request, pk: str) -> Response:
        """Old invoices keep the name and the address that were on them."""
        customer = self.get_object()
        serializer = CustomerSerializer(customer, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as error:
            raise CustomerKnown() from error
        found: Any = self.get_queryset().get(pk=customer.pk)
        return Response(KnownCustomerSerializer(found).data)
