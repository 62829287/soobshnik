from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import User


def online_timeout() -> timedelta:
    minutes = int(getattr(settings, "PRESENCE_TIMEOUT_MINUTES", 3))
    return timedelta(minutes=minutes)


def is_user_online(user: User) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    last_seen = getattr(user, "last_seen_at", None)
    if last_seen is None:
        return False
    return timezone.now() - last_seen <= online_timeout()


def touch_presence(user: User, *, force: bool = False) -> None:
    if not user or not getattr(user, "pk", None):
        return
    now = timezone.now()
    last_seen = getattr(user, "last_seen_at", None)
    min_interval = timedelta(seconds=int(getattr(settings, "PRESENCE_TOUCH_SECONDS", 30)))
    if not force and last_seen is not None and now - last_seen < min_interval:
        return
    User.objects.filter(pk=user.pk).update(last_seen_at=now)
    user.last_seen_at = now


def clear_presence(user: User) -> None:
    if not user or not getattr(user, "pk", None):
        return
    User.objects.filter(pk=user.pk).update(last_seen_at=None)
    user.last_seen_at = None
