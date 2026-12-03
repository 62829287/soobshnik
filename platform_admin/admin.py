from django.contrib import admin

from .models import AuditLog, DataArchive, DatabaseBackup, MaintenanceSettings


@admin.register(DatabaseBackup)
class DatabaseBackupAdmin(admin.ModelAdmin):
    list_display = (
        "file_name",
        "status",
        "is_automatic",
        "created_by",
        "file_size",
        "created_at",
        "finished_at",
    )
    list_filter = ("status", "is_automatic")
    readonly_fields = (
        "created_by",
        "file_name",
        "file_path",
        "file_size",
        "status",
        "error_message",
        "is_automatic",
        "created_at",
        "finished_at",
    )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor_username", "action", "message", "ip_address")
    list_filter = ("action",)
    search_fields = ("actor_username", "message", "path", "object_repr")
    readonly_fields = [f.name for f in AuditLog._meta.fields]


@admin.register(DataArchive)
class DataArchiveAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "status",
        "posts_count",
        "comments_count",
        "older_than_days",
        "is_automatic",
        "created_at",
    )
    list_filter = ("status", "is_automatic")


@admin.register(MaintenanceSettings)
class MaintenanceSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "auto_backup_enabled",
        "auto_backup_interval_hours",
        "auto_archive_enabled",
        "archive_older_than_days",
        "updated_at",
    )
