
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils.text import slugify


class Community(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)

    tags = models.CharField(max_length=255, blank=True)
    cover = models.ImageField(upload_to="community_covers/", blank=True, null=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_communities",
    )
    is_public = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "communities"

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "community"
            slug = base
            idx = 1
            while Community.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                idx += 1
                slug = f"{base}-{idx}"
            self.slug = slug
        super().save(*args, **kwargs)

    def tag_list(self) -> list[str]:
        raw = (self.tags or "").replace(";", ",").replace("#", " ")
        parts = []
        for chunk in raw.replace(",", " ").split():
            tag = chunk.strip().lower()
            if tag and tag not in parts:
                parts.append(tag)
        return parts

    def user_is_member(self, user) -> bool:
        if not user or not user.is_authenticated:
            return False
        if self.owner_id == user.id:
            return True
        return self.memberships.filter(user=user).exists()

    def user_can_post(self, user) -> bool:
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if self.owner_id == user.id:
            return True
        membership = self.memberships.filter(user=user).first()
        if not membership:
            return False
        if membership.role in {
            CommunityMembership.MembershipRole.ADMIN,
            CommunityMembership.MembershipRole.MODERATOR,
        }:
            return True
        return bool(membership.can_post)


class CommunityMembership(models.Model):
    class MembershipRole(models.TextChoices):
        MEMBER = "member", "Участник"
        MODERATOR = "moderator", "Модератор сообщества"
        ADMIN = "admin", "Админ сообщества"

    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="community_memberships",
    )
    role = models.CharField(
        max_length=16,
        choices=MembershipRole.choices,
        default=MembershipRole.MEMBER,
    )
    can_post = models.BooleanField(
        default=False,
        help_text="Может публиковать посты от имени сообщества",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("community", "user")
        ordering = ["-joined_at"]

    def __str__(self) -> str:
        return f"{self.user} @ {self.community}"

    @property
    def effective_can_post(self) -> bool:
        if self.community.owner_id == self.user_id:
            return True
        if self.role in {self.MembershipRole.ADMIN, self.MembershipRole.MODERATOR}:
            return True
        return bool(self.can_post)
