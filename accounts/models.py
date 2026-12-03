
from __future__ import annotations

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone

from .fields import EncryptedTextField


class UserManager(BaseUserManager):
    use_in_migrations = False

    def _create_user(self, email, username, password, **extra_fields):
        if not email:
            raise ValueError("Email обязателен")
        if not username:
            raise ValueError("Логин обязателен")
        email = self.normalize_email(email)
        user = self.model(email=email, username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, username, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, username, password, **extra_fields)

    def create_superuser(self, email, username, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_email_confirmed", True)
        extra_fields.setdefault("is_identity_verified", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        user = self._create_user(email, username, password, **extra_fields)
        Role.ensure_defaults()
        superadmin = Role.objects.get(code=settings.ROLE_SUPERADMIN)
        user.role = superadmin
        user.save(update_fields=["role"])
        Profile.objects.get_or_create(user=user)
        return user


class Role(models.Model):

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True)

    can_moderate_content = models.BooleanField(default=False)
    can_review_verification = models.BooleanField(default=False)
    can_manage_backups = models.BooleanField(default=False)
    can_manage_roles = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def ensure_defaults(cls) -> None:
        defaults = {
            settings.ROLE_MEMBER: {
                "name": "Участник",
                "description": "Обычный пользователь.",
            },
            settings.ROLE_MODERATOR: {
                "name": "Модератор",
                "description": "Разбирает жалобы, скрывает посты и комментарии.",
                "can_moderate_content": True,
            },
            settings.ROLE_SUPPORT: {
                "name": "Поддержка",
                "description": "Проверяет заявки на верификацию.",
                "can_review_verification": True,
            },
            settings.ROLE_SUPERADMIN: {
                "name": "Суперпользователь",
                "description": "Полный доступ к платформе.",
                "can_moderate_content": True,
                "can_review_verification": True,
                "can_manage_backups": True,
                "can_manage_roles": True,
            },
        }
        for code, payload in defaults.items():
            cls.objects.update_or_create(code=code, defaults=payload)
        cls.objects.filter(code="community_manager").delete()


class User(AbstractUser):

    email = models.EmailField(unique=True)
    nickname = models.CharField(max_length=64, blank=True)
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        related_name="users",
        null=True,
        blank=True,
    )
    is_email_confirmed = models.BooleanField(default=False)
    is_identity_verified = models.BooleanField(default=False)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    is_blocked = models.BooleanField(default=False)
    block_reason = models.TextField(blank=True, default="")
    blocked_at = models.DateTimeField(null=True, blank=True)
    blocked_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blocked_users",
    )

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.display_name

    @property
    def display_name(self) -> str:
        return self.nickname or self.username

    @property
    def is_online(self) -> bool:
        from .presence import is_user_online

        return is_user_online(self)

    @property
    def avatar_url(self) -> str | None:
        profile = getattr(self, "profile", None)
        if profile and profile.avatar:
            return profile.avatar.url
        return None

    @property
    def background_url(self) -> str | None:
        profile = getattr(self, "profile", None)
        if profile and profile.background:
            return profile.background.url
        return None

    @property
    def bio(self) -> str:
        profile = getattr(self, "profile", None)
        return profile.bio if profile else ""

    @property
    def can_use_app(self) -> bool:
        return (
            self.is_email_confirmed
            and self.is_identity_verified
            and not self.is_blocked
        )

    def has_role(self, code: str) -> bool:
        return bool(self.role and self.role.code == code)

    def has_capability(self, flag: str) -> bool:
        if self.is_superuser:
            return True
        if not self.role:
            return False
        return bool(getattr(self.role, flag, False))

    def is_moderation_protected(self) -> bool:
        if self.is_superuser:
            return True
        if self.has_role(settings.ROLE_SUPERADMIN):
            return True
        if self.has_role(settings.ROLE_MODERATOR):
            return True
        if self.has_capability("can_manage_roles"):
            return True
        return False


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, null=True)
    background = models.ImageField(upload_to="backgrounds/", blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Профиль {self.user.display_name}"


class PersonalData(models.Model):

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="personal_data")
    full_name = EncryptedTextField()
    passport_series = EncryptedTextField()
    passport_number = EncryptedTextField()
    birth_date = EncryptedTextField()
    issued_by = EncryptedTextField()
    issue_date = EncryptedTextField()
    department_code = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Personal data"

    def __str__(self) -> str:
        return f"ПДн пользователя #{self.user_id}"


class EmailConfirmationCode(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="email_codes")
    code = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Код для {self.user.email}"

    @property
    def is_valid(self) -> bool:
        return not self.is_used and timezone.now() <= self.expires_at

    @classmethod
    def issue_for(cls, user: User) -> "EmailConfirmationCode":
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        ttl = timedelta(minutes=settings.EMAIL_CONFIRMATION_CODE_TTL_MINUTES)

        code = f"{secrets.randbelow(1_000_000):06d}"
        return cls.objects.create(
            user=user,
            code=code,
            expires_at=timezone.now() + ttl,
        )


class VerificationRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        APPROVED = "approved", "Одобрено"
        REJECTED = "rejected", "Отклонено"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="verification_requests")
    personal_data = models.ForeignKey(
        PersonalData,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verification_requests",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    reviewer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_verifications",
    )
    review_comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Верификация #{self.pk} ({self.status})"
