from django.conf import settings

from companies.models import Company
from money.models import PaymentAccount, Provider

from .base import InvalidSignature, Paid, ProviderApi, ProviderError
from .practice import PracticeBank
from .razorpay import Razorpay

__all__ = ["InvalidSignature", "Paid", "ProviderApi", "ProviderError", "provider_of"]


def name_of(company: Company) -> Provider | None:
    """How this company gets paid. None if it can't be paid yet."""
    if PaymentAccount.objects.filter(company=company).exists():
        return Provider.RAZORPAY
    # Nobody must ever get a real camera for practice money.
    return Provider.PRACTICE if company.erase_after or settings.PRACTICE_PAYMENTS else None


def provider_of(company_id: int, name: str) -> ProviderApi:
    if name == Provider.PRACTICE:
        return PracticeBank(company_id)
    return Razorpay(PaymentAccount.objects.get(company_id=company_id))
