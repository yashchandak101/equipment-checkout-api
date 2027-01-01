import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from companies.accounts import may_send_emails
from companies.models import Company
from companies.tenancy import for_all_companies, for_company

from . import services
from .models import Workbook

logger = logging.getLogger(__name__)


@shared_task
def write_workbook(workbook_id: str) -> None:
    with for_all_companies():
        workbooks = Workbook.objects.select_related("company")
        workbook = workbooks.filter(pk=workbook_id, status=Workbook.Status.WAITING).first()
    if workbook:
        with for_company(workbook.company_id):
            services.write(workbook)


@shared_task
def write_missed_workbooks() -> None:
    """The queue was away when someone asked for these."""
    a_minute_ago = timezone.now() - timedelta(minutes=1)
    with for_all_companies():
        waiting = Workbook.objects.filter(
            status=Workbook.Status.WAITING, created_at__lt=a_minute_ago
        )
        for workbook_id in waiting.values_list("pk", flat=True)[:100]:
            write_workbook.delay(str(workbook_id))


@shared_task
def send_monthly_reports() -> None:
    companies = Company.objects.filter(monthly_report=True, erase_after=None)
    for company in companies:
        with for_company(company.pk):
            try:
                if may_send_emails(company) and services.send_monthly_report(company):
                    logger.info("monthly report sent", extra={"company_id": company.pk})
            except Exception:
                # The others still get theirs.
                logger.exception("a monthly report failed", extra={"company_id": company.pk})


@shared_task
def forget_old_workbooks() -> None:
    with for_all_companies():
        forgotten = services.forget_old_workbooks()
    if forgotten:
        logger.info("old workbooks deleted", extra={"deleted": forgotten})
