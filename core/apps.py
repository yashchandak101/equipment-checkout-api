from django.apps import AppConfig, apps
from django.db.models.signals import post_migrate


class CoreConfig(AppConfig):
    name = "core"

    def ready(self) -> None:
        from .access import MANAGER_PERMISSIONS, sync_manager_group

        # Django creates each app's permissions in this same signal, just before our
        # handler runs. So it has to run once for every app the group needs.
        for label in {name.split(".")[0] for name in MANAGER_PERMISSIONS}:
            post_migrate.connect(sync_manager_group, sender=apps.get_app_config(label))
