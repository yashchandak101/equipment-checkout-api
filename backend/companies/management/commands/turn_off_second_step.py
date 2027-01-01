from typing import Any

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError, CommandParser

from companies.accounts import forget_second_step, sign_out_everywhere


class Command(BaseCommand):
    help = (
        "For someone who lost their phone and their recovery codes. Make sure that it's really"
        " them first, and not only by email: call them."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("email")

    def handle(self, *args: Any, email: str, **options: Any) -> None:
        user = User.objects.filter(username=email.lower()).first()
        if user is None:
            raise CommandError("There's no account with this email.")
        forget_second_step(user)
        sign_out_everywhere(user)
        self.stdout.write(f"{user.email} signs in with only the password now.")
