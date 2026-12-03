
from django.core.management.base import BaseCommand

from platform_admin.maintenance import (
    archive_old_content,
    create_system_backup,
    maybe_run_scheduled_tasks,
)
from platform_admin.models import MaintenanceSettings


class Command(BaseCommand):
    help = "Создать автобэкап и/или архивировать старые данные"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force-backup",
            action="store_true",
            help="Создать бэкап независимо от интервала",
        )
        parser.add_argument(
            "--force-archive",
            action="store_true",
            help="Запустить архивацию независимо от интервала",
        )
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Порог возраста данных для архивации (дней)",
        )

    def handle(self, *args, **options):
        cfg = MaintenanceSettings.get_solo()
        if options["force_backup"]:
            backup = create_system_backup(note="cli-force", is_automatic=True)
            cfg.last_auto_backup_at = backup.finished_at
            cfg.save(update_fields=["last_auto_backup_at", "updated_at"])
            self.stdout.write(
                self.style.SUCCESS(f"Бэкап #{backup.id}: {backup.status} {backup.file_name}")
            )
        if options["force_archive"]:
            archive = archive_old_content(
                older_than_days=options["days"],
                is_automatic=True,
                note="cli-force",
            )
            cfg.last_auto_archive_at = archive.created_at
            cfg.save(update_fields=["last_auto_archive_at", "updated_at"])
            self.stdout.write(
                self.style.SUCCESS(
                    f"Архив #{archive.id}: {archive.posts_count} постов, "
                    f"{archive.comments_count} комментариев"
                )
            )
        if not options["force_backup"] and not options["force_archive"]:
            result = maybe_run_scheduled_tasks()
            self.stdout.write(self.style.SUCCESS(f"Плановое обслуживание: {result}"))
