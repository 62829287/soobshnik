
from __future__ import annotations

from datetime import datetime

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from accounts.models import User
from communities.models import Community, CommunityMembership

from .models import (
    ArchivedAttachment,
    ArchivedComment,
    ArchivedLike,
    ArchivedPost,
    Attachment,
    Comment,
    Like,
    Post,
)


def is_archived_post(post) -> bool:
    return isinstance(post, ArchivedPost)


@transaction.atomic
def move_post_to_archive(post: Post) -> ArchivedPost:
    if ArchivedPost.objects.filter(pk=post.pk).exists():
        post.delete()
        return ArchivedPost.objects.get(pk=post.pk)

    attachments = list(post.attachments.all())
    likes = list(post.likes.all())
    comments = list(post.comments.order_by("id"))

    archived = ArchivedPost(
        id=post.pk,
        author=post.author,
        community=post.community,
        title=post.title,
        body=post.body,
        post_type=post.post_type,
        media_layout=post.media_layout,
        is_published=post.is_published,
        is_hidden=post.is_hidden,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )
    archived.save(force_insert=True)

    for att in attachments:
        aa = ArchivedAttachment(
            post=archived,
            attachment_type=att.attachment_type,
            original_name=att.original_name,
            uploaded_at=att.uploaded_at,
        )
        if att.file:
            aa.file.name = att.file.name
        aa.save()

    for like in likes:
        ArchivedLike.objects.create(
            post=archived,
            user=like.user,
            created_at=like.created_at,
        )

    old_to_new: dict[int, ArchivedComment] = {}
    for comment in comments:
        ac = ArchivedComment(
            post=archived,
            author=comment.author,
            body=comment.body,
            is_hidden=comment.is_hidden,
            created_at=comment.created_at,
            updated_at=comment.updated_at,
            parent=None,
        )
        ac.save()
        old_to_new[comment.id] = ac

    for comment in comments:
        if comment.parent_id and comment.parent_id in old_to_new:
            ac = old_to_new[comment.id]
            ac.parent = old_to_new[comment.parent_id]
            ac.save(update_fields=["parent"])


    post.delete()
    return archived


def get_post_by_id(pk: int):
    post = (
        Post.objects.select_related("author", "author__profile", "community")
        .prefetch_related("attachments", "likes")
        .filter(pk=pk)
        .first()
    )
    if post:
        return post
    return (
        ArchivedPost.objects.select_related("author", "author__profile", "community")
        .prefetch_related("attachments", "likes")
        .filter(pk=pk)
        .first()
    )


def _scope_filter_for(user: User) -> Q:
    member_ids = list(
        CommunityMembership.objects.filter(user=user).values_list("community_id", flat=True)
    )
    owned_ids = list(Community.objects.filter(owner=user).values_list("id", flat=True))
    allowed = set(member_ids) | set(owned_ids)
    return Q(community__isnull=True) | Q(community_id__in=allowed)


def hot_feed_queryset(user: User) -> QuerySet:
    qs = (
        Post.objects.filter(is_published=True, is_hidden=False)
        .select_related("author", "author__profile", "author__role", "community")
        .prefetch_related("attachments", "likes", "comments")
    )
    scope = _scope_filter_for(user)
    return qs.filter(scope) if scope else qs


def archived_feed_queryset(user: User) -> QuerySet:
    qs = (
        ArchivedPost.objects.filter(is_published=True, is_hidden=False)
        .select_related("author", "author__profile", "author__role", "community")
        .prefetch_related("attachments", "likes", "comments")
    )
    scope = _scope_filter_for(user)
    return qs.filter(scope) if scope else qs


def _parse_before(before: str | None):
    if not before:
        return None
    value = parse_datetime(before)
    if value is None:
        try:
            value = datetime.fromisoformat(before.replace("Z", "+00:00"))
        except ValueError:
            return None
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_current_timezone())
    return value


def merged_feed_for(user: User, *, limit: int = 50, before: str | None = None) -> list:
    cutoff = _parse_before(before)
    hot = hot_feed_queryset(user)
    cold = archived_feed_queryset(user)
    if cutoff is not None:
        hot = hot.filter(created_at__lt=cutoff)
        cold = cold.filter(created_at__lt=cutoff)


    chunk = max(limit, 1)
    items = list(hot[:chunk]) + list(cold[:chunk])
    items.sort(key=lambda p: p.created_at, reverse=True)
    return items[:chunk]


def has_older_posts(user: User, *, before_dt) -> bool:
    hot = hot_feed_queryset(user).filter(created_at__lt=before_dt)
    cold = archived_feed_queryset(user).filter(created_at__lt=before_dt)
    return hot.exists() or cold.exists()


def personal_posts_merged(user: User, *, limit: int = 50, before: str | None = None) -> list:
    cutoff = _parse_before(before)
    hot = Post.objects.filter(
        author=user, community__isnull=True, is_published=True, is_hidden=False
    ).select_related("author", "author__profile").prefetch_related("attachments", "likes", "comments")
    cold = ArchivedPost.objects.filter(
        author=user, community__isnull=True, is_published=True, is_hidden=False
    ).select_related("author", "author__profile").prefetch_related("attachments", "likes", "comments")
    if cutoff is not None:
        hot = hot.filter(created_at__lt=cutoff)
        cold = cold.filter(created_at__lt=cutoff)
    items = list(hot[:limit]) + list(cold[:limit])
    items.sort(key=lambda p: p.created_at, reverse=True)
    return items[:limit]


def community_posts_merged(community, *, limit: int = 50, before: str | None = None) -> list:
    cutoff = _parse_before(before)
    hot = community.posts.filter(is_published=True, is_hidden=False).select_related(
        "author", "author__profile", "community"
    ).prefetch_related("attachments", "likes", "comments")
    cold = community.archived_posts.filter(is_published=True, is_hidden=False).select_related(
        "author", "author__profile", "community"
    ).prefetch_related("attachments", "likes", "comments")
    if cutoff is not None:
        hot = hot.filter(created_at__lt=cutoff)
        cold = cold.filter(created_at__lt=cutoff)
    items = list(hot[:limit]) + list(cold[:limit])
    items.sort(key=lambda p: p.created_at, reverse=True)
    return items[:limit]


def has_older_personal(user: User, before_dt) -> bool:
    return (
        Post.objects.filter(
            author=user, community__isnull=True, is_published=True, is_hidden=False, created_at__lt=before_dt
        ).exists()
        or ArchivedPost.objects.filter(
            author=user, community__isnull=True, is_published=True, is_hidden=False, created_at__lt=before_dt
        ).exists()
    )


def has_older_community(community, before_dt) -> bool:
    return (
        community.posts.filter(is_published=True, is_hidden=False, created_at__lt=before_dt).exists()
        or community.archived_posts.filter(
            is_published=True, is_hidden=False, created_at__lt=before_dt
        ).exists()
    )


@transaction.atomic
def toggle_like_any(*, user: User, post) -> tuple[bool, int]:
    if hasattr(post, "_prefetched_objects_cache"):
        post._prefetched_objects_cache.pop("likes", None)

    if isinstance(post, ArchivedPost):
        existing = ArchivedLike.objects.filter(user=user, post=post).first()
        if existing:
            existing.delete()
            return False, ArchivedLike.objects.filter(post_id=post.pk).count()
        ArchivedLike.objects.create(post=post, user=user, created_at=timezone.now())
        return True, ArchivedLike.objects.filter(post_id=post.pk).count()

    existing = Like.objects.filter(user=user, post=post).first()
    if existing:
        existing.delete()
        return False, Like.objects.filter(post_id=post.pk).count()
    Like.objects.create(user=user, post=post)
    return True, Like.objects.filter(post_id=post.pk).count()


@transaction.atomic
def add_comment_any(*, author: User, post, body: str, parent=None):
    body = (body or "").strip()
    if not body:
        raise ValueError("Комментарий не может быть пустым")
    if isinstance(post, ArchivedPost):
        parent_obj = None
        if parent is not None:
            parent_obj = parent if isinstance(parent, ArchivedComment) else None
        return ArchivedComment.objects.create(
            post=post,
            author=author,
            body=body,
            parent=parent_obj,
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )
    return Comment.objects.create(author=author, post=post, body=body, parent=parent)


@transaction.atomic
def delete_post_any(*, user: User, post) -> None:
    from . import services

    if not services.user_can_delete_post(user=user, post=post):
        raise PermissionError("Недостаточно прав для скрытия этого поста")
    if getattr(post, "is_hidden", False):
        return
    post.is_hidden = True
    post.save(update_fields=["is_hidden"])


@transaction.atomic
def restore_post_from_archive(archived: ArchivedPost) -> Post:
    if Post.objects.filter(pk=archived.pk).exists():
        archived.delete()
        return Post.objects.get(pk=archived.pk)

    attachments = list(archived.attachments.all())
    likes = list(archived.likes.all())
    comments = list(archived.comments.order_by("id"))

    post = Post(
        id=archived.pk,
        author=archived.author,
        community=archived.community,
        title=archived.title,
        body=archived.body,
        post_type=archived.post_type,
        media_layout=archived.media_layout,
        is_published=archived.is_published,
        is_hidden=archived.is_hidden,
        created_at=archived.created_at,
        updated_at=archived.updated_at,
    )
    post.save(force_insert=True)
    Post.objects.filter(pk=post.pk).update(
        created_at=archived.created_at,
        updated_at=archived.updated_at,
    )

    for att in attachments:
        aa = Attachment(
            post=post,
            attachment_type=att.attachment_type,
            original_name=att.original_name,
            uploaded_at=att.uploaded_at,
        )
        if att.file:
            aa.file.name = att.file.name
        aa.save()
        if att.uploaded_at:
            Attachment.objects.filter(pk=aa.pk).update(uploaded_at=att.uploaded_at)

    for like in likes:
        Like.objects.create(post=post, user=like.user, created_at=like.created_at)
        Like.objects.filter(post=post, user=like.user).update(created_at=like.created_at)

    old_to_new: dict[int, Comment] = {}
    for comment in comments:
        c = Comment(
            post=post,
            author=comment.author,
            body=comment.body,
            is_hidden=comment.is_hidden,
            created_at=comment.created_at,
            updated_at=comment.updated_at,
            parent=None,
        )
        c.save()
        Comment.objects.filter(pk=c.pk).update(
            created_at=comment.created_at,
            updated_at=comment.updated_at,
        )
        old_to_new[comment.id] = c

    for comment in comments:
        if comment.parent_id and comment.parent_id in old_to_new:
            c = old_to_new[comment.id]
            c.parent = old_to_new[comment.parent_id]
            c.save(update_fields=["parent"])

    archived.delete()
    return post
