
from __future__ import annotations

from django.conf import settings
from django.db import models

from communities.models import Community


class Post(models.Model):
    class PostType(models.TextChoices):
        TEXT = "text", "Текст"
        IMAGE = "image", "Изображение"
        ARTICLE = "article", "Статья"
        MIXED = "mixed", "Смешанный"

    class MediaLayout(models.TextChoices):
        COLLAGE = "collage", "Коллаж"
        SCROLL = "scroll", "Карусель"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="posts",
    )
    community = models.ForeignKey(
        Community,
        on_delete=models.CASCADE,
        related_name="posts",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    post_type = models.CharField(max_length=16, choices=PostType.choices, default=PostType.TEXT)
    media_layout = models.CharField(
        max_length=16,
        choices=MediaLayout.choices,
        default=MediaLayout.COLLAGE,
    )
    is_published = models.BooleanField(default=True)
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title or f"Пост #{self.pk}"

    @property
    def likes_count(self) -> int:
        return self.likes.count()

    @property
    def comments_count(self) -> int:
        return self.comments.count()


class Attachment(models.Model):
    class AttachmentType(models.TextChoices):
        IMAGE = "image", "Изображение"
        FILE = "file", "Файл"
        DOCUMENT = "document", "Документ"

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="attachments/%Y/%m/")
    attachment_type = models.CharField(
        max_length=16,
        choices=AttachmentType.choices,
        default=AttachmentType.FILE,
    )
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.original_name or self.file.name

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = getattr(self.file, "name", "") or ""
        name = (self.original_name or (self.file.name if self.file else "") or "").lower()
        content_type = ""
        if self.file and hasattr(self.file, "file") and hasattr(self.file.file, "content_type"):
            content_type = (self.file.file.content_type or "").lower()
        elif self.file and hasattr(self.file, "content_type"):
            content_type = (self.file.content_type or "").lower()
        if (
            name.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic"))
            or content_type.startswith("image/")
        ):
            self.attachment_type = self.AttachmentType.IMAGE
        elif name.endswith((".pdf", ".doc", ".docx", ".txt", ".odt", ".rtf")):
            self.attachment_type = self.AttachmentType.DOCUMENT
        super().save(*args, **kwargs)

    @property
    def is_image(self) -> bool:
        return self.attachment_type == self.AttachmentType.IMAGE


class Like(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="likes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "user")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user} ♥ {self.post_id}"


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
    )
    body = models.TextField()
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Комментарий #{self.pk}"


class PostReport(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает"
        RESOLVED = "resolved", "Пост удалён"
        DISMISSED = "dismissed", "Отклонена"

    post_id = models.BigIntegerField(db_index=True)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="post_reports",
    )
    reason = models.CharField(max_length=280, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_post_reports",
    )

    class Meta:
        ordering = ["-created_at"]
        unique_together = ("post_id", "reporter")

    def __str__(self) -> str:
        return f"Жалоба #{self.pk} на пост #{self.post_id}"

    def resolve_post(self):
        from . import archive as archive_ops

        return archive_ops.get_post_by_id(self.post_id)


class ArchivedPost(models.Model):

    id = models.BigIntegerField(primary_key=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="archived_posts",
    )
    community = models.ForeignKey(
        Community,
        on_delete=models.CASCADE,
        related_name="archived_posts",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    post_type = models.CharField(max_length=16, choices=Post.PostType.choices, default=Post.PostType.TEXT)
    media_layout = models.CharField(
        max_length=16,
        choices=Post.MediaLayout.choices,
        default=Post.MediaLayout.COLLAGE,
    )
    is_published = models.BooleanField(default=True)
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(db_index=True)
    updated_at = models.DateTimeField()
    archived_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title or f"Архив-пост #{self.pk}"

    @property
    def likes_count(self) -> int:
        return self.likes.count()

    @property
    def comments_count(self) -> int:
        return self.comments.count()

    def get_post_type_display(self):
        return dict(Post.PostType.choices).get(self.post_type, self.post_type)


class ArchivedAttachment(models.Model):
    post = models.ForeignKey(ArchivedPost, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="attachments/%Y/%m/")
    attachment_type = models.CharField(
        max_length=16,
        choices=Attachment.AttachmentType.choices,
        default=Attachment.AttachmentType.FILE,
    )
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField()

    def __str__(self) -> str:
        return self.original_name or self.file.name

    @property
    def is_image(self) -> bool:
        return self.attachment_type == Attachment.AttachmentType.IMAGE


class ArchivedLike(models.Model):
    post = models.ForeignKey(ArchivedPost, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="archived_likes",
    )
    created_at = models.DateTimeField()

    class Meta:
        unique_together = ("post", "user")
        ordering = ["-created_at"]


class ArchivedComment(models.Model):
    post = models.ForeignKey(ArchivedPost, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="archived_comments",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
    )
    body = models.TextField()
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Архив-комментарий #{self.pk}"
