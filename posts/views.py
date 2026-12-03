from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from accounts.views import require_verified

from .forms import CommentForm, PostForm
from .models import ArchivedComment, ArchivedLike, Comment, Like, Post, PostReport
from . import archive as archive_ops
from . import services


def _wants_json(request) -> bool:
    accept = request.headers.get("Accept", "")
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in accept
    )


def _collect_upload_files(request):
    files = request.FILES.getlist("files")
    if not files:
        single = request.FILES.get("files")
        if single:
            files = [single]
    return files


@require_verified
def feed(request):
    from communities.services import communities_for_posting

    before = (request.GET.get("before") or "").strip() or None
    posts = services.annotate_can_delete(
        request.user,
        archive_ops.merged_feed_for(request.user, limit=50, before=before),
    )
    has_more = False
    if posts:
        has_more = archive_ops.has_older_posts(request.user, before_dt=posts[-1].created_at)

    liked_ids = set()
    hot_ids = [p.id for p in posts if isinstance(p, Post)]
    cold_ids = [p.id for p in posts if not isinstance(p, Post)]
    if hot_ids:
        liked_ids.update(
            Like.objects.filter(user=request.user, post_id__in=hot_ids).values_list(
                "post_id", flat=True
            )
        )
    if cold_ids:
        liked_ids.update(
            ArchivedLike.objects.filter(user=request.user, post_id__in=cold_ids).values_list(
                "post_id", flat=True
            )
        )

    return render(
        request,
        "posts/feed.html",
        {
            "posts": posts,
            "liked_ids": liked_ids,
            "communities": communities_for_posting(request.user),
            "layout_choices": Post.MediaLayout.choices,
            "has_more": has_more,
            "next_before": posts[-1].created_at.isoformat() if posts and has_more else "",
        },
    )


@require_verified
def post_detail(request, pk):
    post = archive_ops.get_post_by_id(pk)
    if post is None or post.is_hidden:
        messages.error(request, "Пост не найден.")
        return redirect("posts:feed")
    if post.community_id and not (
        post.community.user_is_member(request.user) or post.community.is_public
    ):
        messages.error(request, "Нет доступа к посту этого сообщества.")
        return redirect("posts:feed")

    if isinstance(post, Post):
        comments = post.comments.filter(is_hidden=False).select_related(
            "author", "author__profile"
        )
        liked = post.likes.filter(user=request.user).exists()
    else:
        comments = post.comments.filter(is_hidden=False).select_related(
            "author", "author__profile"
        )
        liked = post.likes.filter(user=request.user).exists()

    services.annotate_can_delete(request.user, [post])
    comments = services.annotate_comments_can_delete(request.user, comments)
    form = CommentForm()
    return render(
        request,
        "posts/detail.html",
        {"post": post, "comments": comments, "liked": liked, "form": form},
    )


@require_verified
@require_POST
def post_delete(request, pk):
    post = archive_ops.get_post_by_id(pk)
    if post is None:
        messages.error(request, "Пост не найден.")
        return redirect("posts:feed")
    next_url = (request.POST.get("next") or "").strip()
    community_slug = post.community.slug if post.community_id else ""
    try:
        services.delete_post(user=request.user, post=post)
        messages.success(request, "Пост удалён.")
    except PermissionError as exc:
        messages.error(request, str(exc))
        if next_url == "detail":
            return redirect("posts:detail", pk=pk)
        return redirect("posts:feed")

    if next_url == "community" and community_slug:
        return redirect("communities:detail", slug=community_slug)
    if next_url.startswith("profile:"):
        username = next_url.split(":", 1)[1]
        return redirect("accounts:user_profile", username=username)
    return redirect("posts:feed")


def _report_next_redirect(request, pk):
    next_url = (request.POST.get("next") or "").strip()
    if next_url == "detail":
        return redirect("posts:detail", pk=pk)
    if next_url == "community":
        post = archive_ops.get_post_by_id(pk)
        if post is not None and post.community_id:
            return redirect("communities:detail", slug=post.community.slug)
    if next_url.startswith("profile:"):
        username = next_url.split(":", 1)[1]
        return redirect("accounts:user_profile", username=username)
    return redirect("posts:feed")


@require_verified
@require_POST
def post_report(request, pk):
    post = archive_ops.get_post_by_id(pk)
    if post is None:
        messages.error(request, "Пост не найден.")
        return redirect("posts:feed")
    try:
        _report, created = services.report_post(
            user=request.user,
            post=post,
            reason=(request.POST.get("reason") or "").strip(),
        )
        if created:
            messages.success(request, "Жалоба отправлена модераторам.")
        else:
            messages.info(request, "Вы уже жаловались на этот пост.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    return _report_next_redirect(request, pk)


@require_verified
def reports_queue(request):
    if not services.user_can_moderate_reports(request.user):
        messages.error(request, "Недостаточно прав.")
        return redirect("posts:feed")
    pending = list(
        PostReport.objects.filter(status=PostReport.Status.PENDING)
        .select_related("reporter", "reporter__profile")
        .order_by("-created_at")
    )
    for item in pending:
        item.target_post = item.resolve_post()
    return render(
        request,
        "posts/reports_queue.html",
        {"pending": pending},
    )


@require_verified
@require_http_methods(["GET", "POST"])
def report_detail(request, pk):
    if not services.user_can_moderate_reports(request.user):
        messages.error(request, "Недостаточно прав.")
        return redirect("posts:feed")
    report = get_object_or_404(
        PostReport.objects.select_related(
            "reporter",
            "reporter__profile",
            "reviewer",
        ),
        pk=pk,
    )
    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        try:
            if action == "delete":
                services.resolve_report_by_deleting_post(user=request.user, report=report)
                messages.success(request, "Пост удалён, жалобы закрыты.")
                return redirect("posts:reports_queue")
            if action == "dismiss":
                services.dismiss_report(user=request.user, report=report)
                messages.success(request, "Жалоба отклонена.")
                return redirect("posts:reports_queue")
            messages.error(request, "Неизвестное действие.")
        except (PermissionError, ValueError) as exc:
            messages.error(request, str(exc))
            return redirect("posts:report_detail", pk=pk)

    related = (
        PostReport.objects.filter(post_id=report.post_id)
        .exclude(pk=report.pk)
        .select_related("reporter", "reporter__profile")
        .order_by("-created_at")
    )
    target_post = report.resolve_post()
    if target_post is not None:
        services.annotate_can_delete(request.user, [target_post])
        target_post.can_report = False
    return render(
        request,
        "posts/report_detail.html",
        {"report": report, "related": related, "target_post": target_post},
    )


@require_verified
@require_http_methods(["GET", "POST"])
def post_create(request):
    form = PostForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST":
        files = _collect_upload_files(request)
        if form.is_valid():
            data = form.cleaned_data
            files = data.get("files") or files
            try:
                post = services.create_post(
                    author=request.user,
                    title=data.get("title") or "",
                    body=data.get("body") or "",
                    post_type=data.get("post_type") or Post.PostType.TEXT,
                    media_layout=data.get("media_layout") or Post.MediaLayout.COLLAGE,
                    community=data.get("community"),
                    files=files,
                )
                messages.success(request, "Пост опубликован.")
                next_url = request.POST.get("next") or ""
                if next_url == "feed":
                    return redirect("posts:feed")
                return redirect("posts:detail", pk=post.pk)
            except (PermissionError, ValueError) as exc:
                messages.error(request, str(exc))
        else:
            for err in form.non_field_errors():
                messages.error(request, err)
            for field, errs in form.errors.items():
                if field == "__all__":
                    continue
                for err in errs:
                    messages.error(
                        request,
                        f"{form.fields.get(field).label if field in form.fields else field}: {err}",
                    )
            if request.POST.get("next") == "feed":
                return redirect("posts:feed")
    return render(request, "posts/create.html", {"form": form})


@require_verified
@require_POST
def post_like(request, pk):
    post = archive_ops.get_post_by_id(pk)
    if post is None:
        if _wants_json(request):
            return JsonResponse({"ok": False, "detail": "Пост не найден"}, status=404)
        messages.error(request, "Пост не найден.")
        return redirect("posts:feed")
    try:
        liked, count = services.toggle_like(user=request.user, post=post)
    except PermissionError as exc:
        if _wants_json(request):
            return JsonResponse({"ok": False, "detail": str(exc)}, status=403)
        messages.error(request, str(exc))
        return redirect("posts:detail", pk=pk)

    if _wants_json(request):
        return JsonResponse({"ok": True, "liked": liked, "likes_count": count})

    next_url = request.POST.get("next")
    if next_url == "feed":
        return redirect("posts:feed")
    return redirect("posts:detail", pk=pk)


@require_verified
@require_POST
def comment_delete(request, pk):
    comment = (
        Comment.objects.select_related("post").filter(pk=pk).first()
        or ArchivedComment.objects.select_related("post").filter(pk=pk).first()
    )
    if comment is None:
        messages.error(request, "Комментарий не найден.")
        return redirect("posts:feed")
    post_id = comment.post_id
    try:
        services.delete_comment(user=request.user, comment=comment)
        messages.success(request, "Комментарий удалён.")
    except PermissionError as exc:
        messages.error(request, str(exc))
    return redirect("posts:detail", pk=post_id)


@require_verified
@require_POST
def post_comment(request, pk):
    post = archive_ops.get_post_by_id(pk)
    if post is None:
        messages.error(request, "Пост не найден.")
        return redirect("posts:feed")
    form = CommentForm(request.POST)
    if form.is_valid():
        try:
            services.add_comment(author=request.user, post=post, body=form.cleaned_data["body"])
            messages.success(request, "Комментарий добавлен.")
        except (PermissionError, ValueError) as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Проверьте текст комментария.")
    return redirect("posts:detail", pk=pk)
