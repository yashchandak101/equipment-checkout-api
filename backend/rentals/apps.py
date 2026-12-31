from django.apps import AppConfig


class RentalsConfig(AppConfig):
    name = "rentals"

    def ready(self) -> None:
        from core.services import item_returned

        from .services import item_came_back

        item_returned.connect(lambda checkout, **kwargs: item_came_back(checkout), weak=False)
