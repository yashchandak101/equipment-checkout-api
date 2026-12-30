from django.apps import AppConfig
from django.db.backends.signals import connection_created


class CompaniesConfig(AppConfig):
    name = "companies"

    def ready(self) -> None:
        from . import checks, schema  # noqa: F401  (loading them registers them)
        from .tenancy import on_new_connection

        connection_created.connect(on_new_connection)
