
from __future__ import annotations

from django.conf import settings
from django.db import models


class DatabaseBackup(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "В очереди"
        SUCCESS = "success", "Успешно"
        FAILED = "failed", "Ошибка"

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="database_backups",
    )
    file_name = models.CharField(max_length=255)
    file_path = models.CharField(max_length=512)
    file_size = models.BigIntegerField(default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)
    is_automatic = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.file_name


class AuditLog(models.Model):

    class Action(models.TextChoices):
        LOGIN = "login", "Вход"
        LOGOUT = "logout", "Выход"
        REGISTER = "register", "Регистрация"
        CREATE = "create", "Создание"
        UPDATE = "update", "Изменение"
        DELETE = "delete", "Удаление"
        VIEW = "view", "Просмотр"
        LIKE = "like", "Лайк"
        UNLIKE = "unlike", "Снятие лайка"
        COMMENT = "comment", "Комментарий"
        JOIN = "join", "Вступление"
        LEAVE = "leave", "Выход из сообщества"
        MODERATE = "moderate", "Модерация"
        BACKUP = "backup", "Бэкап"
        RESTORE = "restore", "Восстановление"
        ARCHIVE = "archive", "Архивация"
        OTHER = "other", "Другое"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor_username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=32, choices=Action.choices, default=Action.OTHER)
    object_type = models.CharField(max_length=64, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    message = models.CharField(max_length=512)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    path = models.CharField(max_length=512, blank=True)
    method = models.CharField(max_length=16, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at", "action"]),
            models.Index(fields=["actor", "-created_at"]),
        ]

    def __str__(self) -> str:
        who = self.actor_username or (self.actor.username if self.actor_id else "система")
        return f"{who}: {self.message}"


class DataArchive(models.Model):

    class Status(models.TextChoices):
        SUCCESS = "success", "Успешно"
        FAILED = "failed", "Ошибка"

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="data_archives",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUCCESS)
    posts_count = models.PositiveIntegerField(default=0)
    comments_count = models.PositiveIntegerField(default=0)
    older_than_days = models.PositiveIntegerField(default=90)
    file_name = models.CharField(max_length=255, blank=True)
    file_path = models.CharField(max_length=512, blank=True)
    file_size = models.BigIntegerField(default=0)
    note = models.CharField(max_length=255, blank=True)
    error_message = models.TextField(blank=True)
    is_automatic = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Архив #{self.pk} ({self.posts_count} постов)"


class MaintenanceSettings(models.Model):

    auto_backup_enabled = models.BooleanField(default=True)
    auto_backup_interval_hours = models.PositiveIntegerField(default=24)
    last_auto_backup_at = models.DateTimeField(null=True, blank=True)

    auto_archive_enabled = models.BooleanField(default=True)
    archive_older_than_days = models.PositiveIntegerField(default=90)
    auto_archive_interval_hours = models.PositiveIntegerField(default=24)
    last_auto_archive_at = models.DateTimeField(null=True, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Maintenance settings"

    def __str__(self) -> str:
        return "Настройки обслуживания"

    @classmethod
    def get_solo(cls) -> "MaintenanceSettings":
        from django.conf import settings as dj_settings
        from django.utils import timezone

        now = timezone.now()
        obj, _created = cls.objects.get_or_create(
            pk=1,
            defaults={
                "auto_backup_interval_hours": getattr(
                    dj_settings, "AUTO_BACKUP_INTERVAL_HOURS", 24
                ),
                "archive_older_than_days": getattr(
                    dj_settings, "ARCHIVE_OLDER_THAN_DAYS", 90
                ),

                "last_auto_backup_at": now,
                "last_auto_archive_at": now,
            },
        )
        return obj
