from django.contrib import admin

from .models import (
    ArchivedAttachment,
    ArchivedComment,
    ArchivedLike,
    ArchivedPost,
    Attachment,
    Comment,
    Like,
    Post,
    PostReport,
)


class AttachmentInline(admin.TabularInline):
    model = Attachment
    extra = 0


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "author", "community", "post_type", "is_hidden", "created_at")
    list_filter = ("post_type", "is_hidden", "is_published")
    search_fields = ("title", "body", "author__username")
    inlines = [AttachmentInline]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "author", "is_hidden", "created_at")
    list_filter = ("is_hidden",)


@admin.register(Like)
class LikeAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "created_at")


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ("post", "original_name", "attachment_type", "uploaded_at")


@admin.register(PostReport)
class PostReportAdmin(admin.ModelAdmin):
    list_display = ("id", "post_id", "reporter", "status", "created_at", "reviewed_at")
    list_filter = ("status",)
    search_fields = ("reason", "reporter__username")


class ArchivedAttachmentInline(admin.TabularInline):
    model = ArchivedAttachment
    extra = 0
    readonly_fields = ("file", "attachment_type", "original_name", "uploaded_at")


@admin.register(ArchivedPost)
class ArchivedPostAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "author", "community", "created_at", "archived_at")
    list_filter = ("post_type", "is_hidden", "is_published")
    search_fields = ("title", "body", "author__username")
    inlines = [ArchivedAttachmentInline]
    readonly_fields = ("id", "created_at", "updated_at", "archived_at")


@admin.register(ArchivedComment)
class ArchivedCommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "author", "is_hidden", "created_at")
    list_filter = ("is_hidden",)


@admin.register(ArchivedLike)
class ArchivedLikeAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "created_at")
