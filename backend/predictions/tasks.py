import logging

from celery import shared_task

from companies.models import Company
from companies.tenancy import for_company

from . import services

logger = logging.getLogger(__name__)


@shared_task
def learn() -> None:
    """Every night. A demo learns once, when someone opens it."""
    companies = Company.objects.filter(predicts_late=True, erase_after=None)
    for company_id in companies.values_list("pk", flat=True):
        learn_from.delay(str(company_id))


@shared_task
def learn_from(company_id: str) -> None:
    company = Company.objects.filter(pk=company_id, predicts_late=True).first()
    if company is None:
        return
    with for_company(company.pk):
        model = services.learn_from(company)
    logger.info(
        "learned who comes back late",
        extra={"company_id": company.pk, "report": model.report if model else "too little"},
    )
