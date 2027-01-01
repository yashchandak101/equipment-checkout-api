from django.apps import AppConfig


class AssistantConfig(AppConfig):
    name = "assistant"

    def ready(self) -> None:
        # These register the tools. The API needs them too, for when someone presses a button.
        from . import changing, looking  # noqa: F401
