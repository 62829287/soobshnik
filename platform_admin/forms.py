from django import forms

from accounts.models import Role, User
from communities.models import Community
from posts.models import ArchivedPost, Post

from .models import MaintenanceSettings


class UserAdminForm(forms.ModelForm):

    SELF_LOCK_FIELDS = (
        "role",
        "is_active",
        "is_staff",
        "is_email_confirmed",
        "is_identity_verified",
    )

    class Meta:
        model = User
        fields = (
            "email",
            "username",
            "nickname",
            "role",
            "is_active",
            "is_staff",
            "is_email_confirmed",
            "is_identity_verified",
        )
        labels = {
            "email": "Почта",
            "username": "Логин",
            "nickname": "Никнейм",
            "role": "Роль",
            "is_active": "Активен",
            "is_staff": "Доступ в Django Admin",
            "is_email_confirmed": "Почта подтверждена",
            "is_identity_verified": "Верифицирован",
        }

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        if "role" in self.fields:
            self.fields["role"].empty_label = None
            self.fields["role"].required = True
        if self._locks_own_superuser():
            for name in self.SELF_LOCK_FIELDS:
                if name in self.fields:
                    self.fields[name].disabled = True
                    self.fields[name].help_text = "Нельзя изменить у себя как у суперпользователя"

    def _locks_own_superuser(self) -> bool:
        editor = self.editor
        instance = self.instance
        return bool(
            editor
            and instance
            and instance.pk
            and editor.pk == instance.pk
            and (editor.is_superuser or instance.is_superuser)
        )

    def clean(self):
        cleaned = super().clean()
        if not self._locks_own_superuser():
            return cleaned

        cleaned["is_active"] = True
        cleaned["is_staff"] = True
        cleaned["is_email_confirmed"] = True
        cleaned["is_identity_verified"] = True
        cleaned["role"] = self.instance.role
        return cleaned


class RoleAdminForm(forms.ModelForm):
    CAPABILITY_FIELDS = (
        "can_moderate_content",
        "can_review_verification",
        "can_manage_backups",
        "can_manage_roles",
    )

    class Meta:
        model = Role
        fields = (
            "name",
            "description",
            "can_moderate_content",
            "can_review_verification",
            "can_manage_backups",
            "can_manage_roles",
        )
        labels = {
            "name": "Название",
            "description": "Описание",
            "can_moderate_content": "Модерация контента",
            "can_review_verification": "Проверка верификаций",
            "can_manage_backups": "Бэкапы",
            "can_manage_roles": "Полное управление платформой",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.conf import settings

        if self.instance and self.instance.code == settings.ROLE_SUPERADMIN:
            for name in self.CAPABILITY_FIELDS:
                if name in self.fields:
                    self.fields[name].disabled = True
                    self.fields[name].help_text = "Права роли суперпользователя зафиксированы"

    def clean(self):
        cleaned = super().clean()
        from django.conf import settings

        if self.instance and self.instance.code == settings.ROLE_SUPERADMIN:
            for name in self.CAPABILITY_FIELDS:
                cleaned[name] = True
        return cleaned



class CommunityAdminForm(forms.ModelForm):
    class Meta:
        model = Community
        fields = ("name", "description", "tags", "cover", "is_public", "owner")
        labels = {
            "name": "Название",
            "description": "Описание",
            "tags": "Теги",
            "cover": "Обложка / аватар",
            "is_public": "Публичное",
            "owner": "Владелец",
        }


class PostAdminForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = (
            "title",
            "body",
            "post_type",
            "media_layout",
            "community",
            "is_published",
            "is_hidden",
        )
        labels = {
            "title": "Заголовок",
            "body": "Текст",
            "post_type": "Тип",
            "media_layout": "Раскладка фото",
            "community": "Сообщество",
            "is_published": "Опубликован",
            "is_hidden": "Скрыт",
        }


class ArchivedPostAdminForm(forms.ModelForm):
    class Meta:
        model = ArchivedPost
        fields = (
            "title",
            "body",
            "post_type",
            "media_layout",
            "community",
            "is_published",
            "is_hidden",
        )
        labels = {
            "title": "Заголовок",
            "body": "Текст",
            "post_type": "Тип",
            "media_layout": "Раскладка фото",
            "community": "Сообщество",
            "is_published": "Опубликован",
            "is_hidden": "Скрыт",
        }


class MaintenanceSettingsForm(forms.ModelForm):
    class Meta:
        model = MaintenanceSettings
        fields = (
            "auto_backup_enabled",
            "auto_backup_interval_hours",
            "auto_archive_enabled",
            "archive_older_than_days",
            "auto_archive_interval_hours",
        )
        labels = {
            "auto_backup_enabled": "Автобэкап",
            "auto_backup_interval_hours": "Интервал бэкапа (часов)",
            "auto_archive_enabled": "Автоархивация",
            "archive_older_than_days": "Архивировать старше (дней)",
            "auto_archive_interval_hours": "Интервал архивации (часов)",
        }
