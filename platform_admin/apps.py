from django.apps import AppConfig


class PlatformAdminConfig(AppConfig):
    name = "platform_admin"
    verbose_name = "Управление платформой"

    def ready(self):

        try:
            from django.conf import settings

            if getattr(settings, "MAINTENANCE_SCHEDULER_ENABLED", True):
                from .scheduler import start_scheduler

                start_scheduler(
                    check_every_seconds=int(
                        getattr(settings, "MAINTENANCE_CHECK_SECONDS", 300)
                    )
                )
        except Exception:
            pass
