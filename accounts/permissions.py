
from __future__ import annotations

from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsAppUser(BasePermission):

    message = "Нужна подтверждённая почта и верификация личности."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser or user.is_staff:
            return True
        return user.can_use_app


class IsVerifiedOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return bool(user and user.is_authenticated and (user.can_use_app or user.is_superuser))


class HasCapability(BasePermission):
    capability = ""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        cap = getattr(view, "required_capability", None) or self.capability
        if not cap:
            return False
        return user.has_capability(cap)


class CanManageBackups(HasCapability):
    capability = "can_manage_backups"


class CanReviewVerification(HasCapability):
    capability = "can_review_verification"


class CanModerateContent(HasCapability):
    capability = "can_moderate_content"


def user_can_use_app(user) -> bool:
    return bool(user and user.is_authenticated and (user.can_use_app or user.is_superuser or user.is_staff))
