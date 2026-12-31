"""Deletes a company and everything it owns.

For customers who leave and ask for their data to be deleted, and for demo companies
after a day.
"""

from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection, transaction

from common import storage
from core.models import Employee
from tracking.services import forget_trackers_of

from .models import Company, CompanyOwned
from .tenancy import for_company


def erase_company(company_id: int) -> None:
    # What's outside of PostgreSQL goes first. If that fails, the company is still there and
    # this runs again later.
    storage.erase(f"{company_id}/")
    with for_company(company_id):
        forget_trackers_of(company_id)
    owned = [model for model in apps.get_models() if issubclass(model, CompanyOwned)]
    with for_company(company_id), transaction.atomic(), connection.cursor() as cursor:
        accounts = list(
            Employee.objects.filter(company_id=company_id, user__isnull=False).values_list(
                "user_id", flat=True
            )
        )
        # The history refuses deletes. This opens it for one company, until we commit.
        cursor.execute("SELECT set_config('app.erase_company', %s, true)", [str(company_id)])
        for model in owned:
            # The keys between these tables are only checked at the end, so the order is free.
            table = connection.ops.quote_name(model._meta.db_table)
            cursor.execute(f"DELETE FROM {table} WHERE company_id = %s", [company_id])  # noqa: S608
        Company.objects.filter(pk=company_id).delete()
    delete_accounts_without_a_company(accounts)


def delete_accounts_without_a_company(user_ids: list[int]) -> None:
    from .tenancy import for_all_companies

    with for_all_companies():
        still_used = set(
            Employee.objects.filter(user_id__in=user_ids).values_list("user_id", flat=True)
        )
        User.objects.filter(pk__in=set(user_ids) - still_used, is_staff=False).delete()
