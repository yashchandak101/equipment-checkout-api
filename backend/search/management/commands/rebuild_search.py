from typing import Any

from django.core.management.base import BaseCommand, CommandError

from companies.tenancy import for_all_companies
from search import engine, indexing


class Command(BaseCommand):
    help = "Builds the search index again from the database. People can keep searching meanwhile."

    def handle(self, *args: Any, **options: Any) -> None:
        if not engine.is_configured():
            raise CommandError("There's no search engine. Set SEARCH_URL.")
        with for_all_companies():
            name = indexing.rebuild()
        self.stdout.write(self.style.SUCCESS(f"Searches use {name} now."))
