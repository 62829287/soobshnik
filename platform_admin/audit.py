
from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from .models import AuditLog


def _client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_action(
    *,
    actor=None,
    action: str = AuditLog.Action.OTHER,
    message: str,
    object_type: str = "",
    object_id: str | int | None = "",
    object_repr: str = "",
    details: dict[str, Any] | None = None,
    request: HttpRequest | None = None,
) -> AuditLog:
    username = ""
    if actor is not None and getattr(actor, "is_authenticated", False):
        username = getattr(actor, "username", "") or ""
    elif actor is not None and getattr(actor, "pk", None):
        username = getattr(actor, "username", "") or ""
    else:
        actor = None

    path = ""
    method = ""
    if request is not None:
        path = (request.path or "")[:512]
        method = (request.method or "")[:16]
        if actor is None and getattr(request, "user", None) and request.user.is_authenticated:
            actor = request.user
            username = actor.username

    return AuditLog.objects.create(
        actor=actor if actor and getattr(actor, "pk", None) else None,
        actor_username=username,
        action=action,
        object_type=(object_type or "")[:64],
        object_id=str(object_id or "")[:64],
        object_repr=(object_repr or "")[:255],
        message=(message or "")[:512],
        details=details or {},
        ip_address=_client_ip(request),
        path=path,
        method=method,
    )



ACTION_MAP: dict[str, tuple[str, str]] = {
    "accounts:login": (AuditLog.Action.LOGIN, "Вход в систему"),
    "accounts:logout": (AuditLog.Action.LOGOUT, "Выход из системы"),
    "accounts:register": (AuditLog.Action.REGISTER, "Регистрация"),
    "accounts:confirm_email": (AuditLog.Action.UPDATE, "Подтверждение email"),
    "accounts:verification": (AuditLog.Action.UPDATE, "Подача заявки на верификацию"),
    "accounts:profile_edit": (AuditLog.Action.UPDATE, "Изменение профиля"),
    "posts:create": (AuditLog.Action.CREATE, "Создание поста"),
    "posts:like": (AuditLog.Action.LIKE, "Лайк / снятие лайка"),
    "posts:comment": (AuditLog.Action.COMMENT, "Комментарий к посту"),
    "posts:delete": (AuditLog.Action.DELETE, "Удаление поста"),
    "communities:create": (AuditLog.Action.CREATE, "Создание сообщества"),
    "communities:join": (AuditLog.Action.JOIN, "Вступление в сообщество"),
    "communities:leave": (AuditLog.Action.LEAVE, "Выход из сообщества"),
    "platform_admin:backup_create": (AuditLog.Action.BACKUP, "Создание бэкапа"),
    "platform_admin:backup_upload": (AuditLog.Action.BACKUP, "Загрузка бэкапа"),
    "platform_admin:backup_restore": (AuditLog.Action.RESTORE, "Восстановление из бэкапа"),
    "platform_admin:backup_delete": (AuditLog.Action.DELETE, "Удаление бэкапа"),
    "platform_admin:archive_run": (AuditLog.Action.ARCHIVE, "Архивация старых данных"),
    "platform_admin:user_edit": (AuditLog.Action.UPDATE, "Изменение пользователя (админ)"),
    "platform_admin:user_delete": (AuditLog.Action.DELETE, "Удаление пользователя"),
    "platform_admin:user_block": (AuditLog.Action.MODERATE, "Блокировка пользователя (админ)"),
    "platform_admin:user_unblock": (AuditLog.Action.MODERATE, "Разблокировка пользователя (админ)"),
    "accounts:user_block": (AuditLog.Action.MODERATE, "Блокировка пользователя"),
    "accounts:user_unblock": (AuditLog.Action.MODERATE, "Разблокировка пользователя"),
    "platform_admin:post_delete": (AuditLog.Action.DELETE, "Удаление поста (админ)"),
    "platform_admin:post_hide": (AuditLog.Action.MODERATE, "Скрытие/показ поста"),
    "platform_admin:comment_delete": (AuditLog.Action.DELETE, "Удаление комментария"),
    "platform_admin:comment_hide": (AuditLog.Action.MODERATE, "Скрытие/показ комментария"),
    "platform_admin:community_delete": (AuditLog.Action.DELETE, "Удаление сообщества"),
    "platform_admin:role_edit": (AuditLog.Action.UPDATE, "Изменение роли"),
}


SKIP_PREFIXES = (
    "/static/",
    "/media/",
    "/favicon",
    "/admin/jsi18n/",
)


def should_audit_request(request: HttpRequest) -> bool:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return False
    path = request.path or ""
    return not any(path.startswith(p) for p in SKIP_PREFIXES)
