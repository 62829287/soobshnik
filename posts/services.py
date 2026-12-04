
from __future__ import annotations

from django.db import transaction
from django.db.models import Q

from accounts.models import User
from communities.models import Community, CommunityMembership

from django.utils import timezone

from .models import Attachment, Comment, Like, Post, PostReport
from . import archive as archive_ops


def _ensure_app_user(user: User) -> None:
    if not user.can_use_app and not user.is_superuser:
        raise PermissionError("Нужна подтверждённая почта и верификация")


def _ensure_can_react_to_post(*, user: User, post) -> None:
    _ensure_app_user(user)
    if getattr(post, "community_id", None) is None:
        return
    if user.is_superuser:
        return
    community = post.community
    if community is None:
        return
    if not community.user_is_member(user):
        raise PermissionError("Реакции доступны только участникам сообщества")


@transaction.atomic
def create_post(
    *,
    author: User,
    title: str = "",
    body: str = "",
    post_type: str = Post.PostType.TEXT,
    media_layout: str = Post.MediaLayout.COLLAGE,
    community: Community | None = None,
    files=None,
) -> Post:
    _ensure_app_user(author)
    if community is not None:
        if not community.user_can_post(author):
            raise PermissionError("Нет права публиковать в этом сообществе.")
    uploaded_files = [f for f in (files or []) if f]
    if not (body or "").strip() and not uploaded_files:
        raise ValueError("Добавьте текст или вложение")
    if media_layout not in {Post.MediaLayout.COLLAGE, Post.MediaLayout.SCROLL}:
        media_layout = Post.MediaLayout.COLLAGE

    post = Post.objects.create(
        author=author,
        title=(title or "").strip(),
        body=(body or "").strip(),
        post_type=post_type or Post.PostType.TEXT,
        media_layout=media_layout,
        community=community,
    )
    for uploaded in uploaded_files:
        Attachment.objects.create(
            post=post,
            file=uploaded,
            original_name=getattr(uploaded, "name", "") or "",
        )
    if uploaded_files:
        has_text = bool(post.body)
        post.post_type = Post.PostType.MIXED if has_text else Post.PostType.IMAGE
        post.save(update_fields=["post_type"])
    return post


def feed_queryset_for(user: User):
    return archive_ops.hot_feed_queryset(user)


@transaction.atomic
def toggle_like(*, user: User, post) -> tuple[bool, int]:
    _ensure_can_react_to_post(user=user, post=post)
    return archive_ops.toggle_like_any(user=user, post=post)


@transaction.atomic
def add_comment(*, author: User, post, body: str, parent: Comment | None = None):
    _ensure_can_react_to_post(user=author, post=post)
    return archive_ops.add_comment_any(author=author, post=post, body=body, parent=parent)


def _community_staff_can_moderate(
    *,
    user: User,
    community,
    membership: CommunityMembership | None = None,
) -> bool:
    if community is None:
        return False
    if community.owner_id == user.id:
        return True
    if membership is None:
        membership = community.memberships.filter(user=user).first()
    return bool(
        membership
        and membership.role
        in {
            CommunityMembership.MembershipRole.ADMIN,
            CommunityMembership.MembershipRole.MODERATOR,
        }
    )


def user_can_delete_post(
    *,
    user: User,
    post,
    membership: CommunityMembership | None = None,
) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser or user.has_capability("can_moderate_content"):
        return True
    if post.author_id == user.id:
        return True
    if not getattr(post, "community_id", None):
        return False
    return _community_staff_can_moderate(
        user=user,
        community=post.community,
        membership=membership,
    )


def user_can_delete_comment(
    *,
    user: User,
    comment,
    membership: CommunityMembership | None = None,
) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser or user.has_capability("can_moderate_content"):
        return True
    if comment.author_id == user.id:
        return True
    post = getattr(comment, "post", None)
    if post is None or not getattr(post, "community_id", None):
        return False
    return _community_staff_can_moderate(
        user=user,
        community=post.community,
        membership=membership,
    )


def annotate_can_delete(user: User, posts) -> list:
    post_list = list(posts)
    if not post_list:
        return post_list
    if not user or not getattr(user, "is_authenticated", False):
        for post in post_list:
            post.can_delete = False
            post.can_report = False
            post.already_reported = False
        return post_list

    community_ids = {p.community_id for p in post_list if getattr(p, "community_id", None)}
    memberships: dict[int, CommunityMembership] = {}
    if community_ids:
        memberships = {
            m.community_id: m
            for m in CommunityMembership.objects.filter(
                user=user, community_id__in=community_ids
            )
        }

    post_ids = [p.id for p in post_list]
    reported_ids: set[int] = set()
    if post_ids:
        reported_ids = set(
            PostReport.objects.filter(
                reporter=user,
                post_id__in=post_ids,
                status=PostReport.Status.PENDING,
            ).values_list("post_id", flat=True)
        )

    for post in post_list:
        post.can_delete = user_can_delete_post(
            user=user,
            post=post,
            membership=memberships.get(post.community_id) if post.community_id else None,
        )
        already = post.id in reported_ids
        post.already_reported = already
        post.can_report = bool(
            post.author_id != user.id
            and not already
            and not getattr(post, "is_hidden", False)
        )
    return post_list


def user_can_moderate_reports(user: User) -> bool:
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and (user.is_superuser or user.has_capability("can_moderate_content"))
    )


@transaction.atomic
def report_post(*, user: User, post, reason: str = "") -> tuple[PostReport, bool]:
    _ensure_app_user(user)
    if post is None:
        raise ValueError("Пост не найден")
    if getattr(post, "is_hidden", False):
        raise ValueError("Пост недоступен")
    if post.author_id == user.id:
        raise PermissionError("Нельзя пожаловаться на свой пост")
    reason_text = (reason or "").strip()[:280]
    if len(reason_text) < 3:
        raise ValueError("Укажите причину жалобы")
    existing = PostReport.objects.filter(post_id=post.id, reporter=user).first()
    if existing:
        if existing.status == PostReport.Status.PENDING:
            return existing, False
        # Прошлая жалоба уже рассмотрена — открываем её заново.
        existing.reason = reason_text
        existing.status = PostReport.Status.PENDING
        existing.reviewer = None
        existing.reviewed_at = None
        existing.save(update_fields=["reason", "status", "reviewer", "reviewed_at"])
        return existing, True
    report = PostReport.objects.create(
        post_id=post.id,
        reporter=user,
        reason=reason_text,
        status=PostReport.Status.PENDING,
    )
    return report, True


@transaction.atomic
def dismiss_report(*, user: User, report: PostReport) -> PostReport:
    if not user_can_moderate_reports(user):
        raise PermissionError("Недостаточно прав")
    if report.status != PostReport.Status.PENDING:
        return report
    report.status = PostReport.Status.DISMISSED
    report.reviewer = user
    report.reviewed_at = timezone.now()
    report.save(update_fields=["status", "reviewer", "reviewed_at"])
    return report


@transaction.atomic
def resolve_report_by_deleting_post(*, user: User, report: PostReport) -> None:
    if not user_can_moderate_reports(user):
        raise PermissionError("Недостаточно прав")
    post = report.resolve_post()
    if post is not None:
        delete_post(user=user, post=post)
    now = timezone.now()
    PostReport.objects.filter(
        post_id=report.post_id,
        status=PostReport.Status.PENDING,
    ).update(
        status=PostReport.Status.RESOLVED,
        reviewer=user,
        reviewed_at=now,
    )


def annotate_comments_can_delete(user: User, comments) -> list:
    comment_list = list(comments)
    if not comment_list:
        return comment_list
    if not user or not getattr(user, "is_authenticated", False):
        for comment in comment_list:
            comment.can_delete = False
        return comment_list

    community_ids = set()
    for comment in comment_list:
        post = getattr(comment, "post", None)
        if post is not None and getattr(post, "community_id", None):
            community_ids.add(post.community_id)
    memberships: dict[int, CommunityMembership] = {}
    if community_ids:
        memberships = {
            m.community_id: m
            for m in CommunityMembership.objects.filter(
                user=user, community_id__in=community_ids
            )
        }
    for comment in comment_list:
        post = getattr(comment, "post", None)
        membership = None
        if post is not None and post.community_id:
            membership = memberships.get(post.community_id)
        comment.can_delete = user_can_delete_comment(
            user=user,
            comment=comment,
            membership=membership,
        )
    return comment_list


@transaction.atomic
def delete_post(*, user: User, post) -> None:
    _ensure_app_user(user)
    archive_ops.delete_post_any(user=user, post=post)


@transaction.atomic
def delete_comment(*, user: User, comment) -> None:
    _ensure_app_user(user)
    if not user_can_delete_comment(user=user, comment=comment):
        raise PermissionError("Недостаточно прав для скрытия этого комментария")
    if getattr(comment, "is_hidden", False):
        return
    comment.is_hidden = True
    comment.save(update_fields=["is_hidden"])
