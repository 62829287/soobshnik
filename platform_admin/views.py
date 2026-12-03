from pathlib import Path

from django.contrib import messages
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import PersonalData, Role, User, VerificationRequest
from communities.models import Community
from posts.models import ArchivedComment, ArchivedPost, Comment, Post
from posts.archive import get_post_by_id, restore_post_from_archive

from config.sql_security import sanitize_search_query

from .decorators import superadmin_required
from .forms import (
    ArchivedPostAdminForm,
    CommunityAdminForm,
    MaintenanceSettingsForm,
    PostAdminForm,
    RoleAdminForm,
    UserAdminForm,
)
from .models import AuditLog, DataArchive, DatabaseBackup, MaintenanceSettings
from . import db_metrics, maintenance, services


@superadmin_required
def dashboard(request):
    from django.utils import timezone

    stats = {
        "users": User.objects.count(),
        "active_users": User.objects.filter(is_active=True).count(),
        "verified_users": User.objects.filter(is_identity_verified=True).count(),
        "communities": Community.objects.count(),
        "posts": Post.objects.count(),
        "hidden_posts": Post.objects.filter(is_hidden=True).count(),
        "comments": Comment.objects.count(),
        "pending_verifications": VerificationRequest.objects.filter(
            status=VerificationRequest.Status.PENDING
        ).count(),
        "backups": DatabaseBackup.objects.count(),
        "archives": DataArchive.objects.count(),
        "audit_events": AuditLog.objects.count(),
        "archived_posts": ArchivedPost.objects.count(),
    }
    recent_users = User.objects.select_related("role").order_by("-date_joined")[:8]
    recent_posts = Post.objects.select_related(
        "author", "community"
    ).order_by("-created_at")[:8]
    recent_audit = AuditLog.objects.select_related("actor").all()[:10]

    today_start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    today_qs = AuditLog.objects.filter(created_at__gte=today_start)
    by_action = {
        row["action"]: row["count"]
        for row in today_qs.values("action").annotate(count=Count("id"))
    }
    audit_today_total = sum(by_action.values())
    max_count = max(by_action.values(), default=0)

    audit_today_bars = sorted(
        (
            {
                "code": code,
                "label": label,
                "count": count,
                "height": max(12, int(round((count / max_count) * 150))) if max_count else 0,
                "pct": round((count / audit_today_total) * 100) if audit_today_total else 0,
            }
            for code, label in AuditLog.Action.choices
            if (count := by_action.get(code, 0)) > 0
        ),
        key=lambda item: item["count"],
        reverse=True,
    )


    hour_counts = [0] * 24
    for created_at in today_qs.values_list("created_at", flat=True).iterator():
        hour_counts[timezone.localtime(created_at).hour] += 1
    audit_busy_hours = [
        {"label": f"{hour:02d}:00", "count": count}
        for hour, count in enumerate(hour_counts)
        if count
    ]

    return render(
        request,
        "platform_admin/dashboard.html",
        {
            "stats": stats,
            "recent_users": recent_users,
            "recent_posts": recent_posts,
            "recent_audit": recent_audit,
            "maintenance": MaintenanceSettings.get_solo(),
            "audit_today_total": audit_today_total,
            "audit_today_bars": audit_today_bars,
            "audit_busy_hours": audit_busy_hours,
        },
    )


@superadmin_required
def user_list(request):
    q = sanitize_search_query(request.GET.get("q"))
    users = User.objects.select_related("role").order_by("-date_joined")
    if q:
        users = users.filter(
            Q(email__icontains=q)
            | Q(username__icontains=q)
            | Q(nickname__icontains=q)
        )
    return render(request, "platform_admin/users.html", {"users": users[:200], "q": q})


@superadmin_required
@require_http_methods(["GET", "POST"])
def user_edit(request, pk):
    user_obj = get_object_or_404(
        User.objects.select_related("role", "personal_data"),
        pk=pk,
    )
    form = UserAdminForm(request.POST or None, instance=user_obj, editor=request.user)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        if saved.pk == request.user.pk and request.user.is_superuser:
            saved.is_active = True
            saved.is_staff = True
            saved.is_superuser = True
            saved.is_email_confirmed = True
            saved.is_identity_verified = True
            saved.role_id = user_obj.role_id
        saved.save()
        form.save_m2m()
        messages.success(request, "Пользователь обновлён.")
        return redirect("platform_admin:users")
    try:
        personal = user_obj.personal_data
    except PersonalData.DoesNotExist:
        personal = None
    return render(
        request,
        "platform_admin/user_edit.html",
        {
            "form": form,
            "edited_user": user_obj,
            "personal": personal,
        },
    )


@superadmin_required
@require_POST
def user_delete(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    if user_obj.pk == request.user.pk:
        messages.error(request, "Нельзя удалить собственный аккаунт.")
        return redirect("platform_admin:users")
    if user_obj.is_superuser:
        messages.error(request, "Нельзя удалить суперпользователя.")
        return redirect("platform_admin:users")
    email = user_obj.email
    user_obj.delete()
    messages.success(request, f"Пользователь {email} удалён.")
    return redirect("platform_admin:users")


@superadmin_required
@require_POST
def user_block(request, pk):
    from accounts import services as account_services

    user_obj = get_object_or_404(User.objects.select_related("role"), pk=pk)
    reason = (request.POST.get("reason") or "").strip()
    try:
        account_services.block_user(actor=request.user, target=user_obj, reason=reason)
        messages.success(request, f"Пользователь @{user_obj.username} заблокирован.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    return redirect("platform_admin:user_edit", pk=pk)


@superadmin_required
@require_POST
def user_unblock(request, pk):
    from accounts import services as account_services

    user_obj = get_object_or_404(User.objects.select_related("role"), pk=pk)
    try:
        account_services.unblock_user(actor=request.user, target=user_obj)
        messages.success(request, f"Пользователь @{user_obj.username} разблокирован.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    return redirect("platform_admin:user_edit", pk=pk)


@superadmin_required
def role_list(request):
    roles = Role.objects.annotate(users_count=Count("users")).order_by("id")
    return render(request, "platform_admin/roles.html", {"roles": roles})


@superadmin_required
@require_http_methods(["GET", "POST"])
def role_edit(request, pk):
    role = get_object_or_404(Role, pk=pk)
    form = RoleAdminForm(request.POST or None, instance=role)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Роль обновлена.")
        return redirect("platform_admin:roles")
    return render(request, "platform_admin/role_edit.html", {"form": form, "role": role})


@superadmin_required
def community_list(request):
    communities = Community.objects.select_related("owner").annotate(
        members_count=Count("memberships"),
        posts_count=Count("posts"),
    )
    return render(request, "platform_admin/communities.html", {"communities": communities})


@superadmin_required
@require_http_methods(["GET", "POST"])
def community_edit(request, pk):
    community = get_object_or_404(Community, pk=pk)
    form = CommunityAdminForm(request.POST or None, request.FILES or None, instance=community)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Сообщество обновлено.")
        return redirect("platform_admin:communities")
    return render(
        request,
        "platform_admin/community_edit.html",
        {"form": form, "community": community},
    )


@superadmin_required
@require_POST
def community_delete(request, pk):
    community = get_object_or_404(Community, pk=pk)
    name = community.name
    community.delete()
    messages.success(request, f"Сообщество «{name}» удалено.")
    return redirect("platform_admin:communities")


def _get_comment_by_id(pk: int):
    comment = (
        Comment.objects.select_related("author", "post").filter(pk=pk).first()
    )
    if comment:
        return comment
    return (
        ArchivedComment.objects.select_related("author", "post").filter(pk=pk).first()
    )


@superadmin_required
def post_list(request):
    q = sanitize_search_query(request.GET.get("q"))
    hot = Post.objects.select_related("author", "community")
    cold = ArchivedPost.objects.select_related("author", "community")
    if q:
        filt = Q(title__icontains=q) | Q(body__icontains=q)
        hot = hot.filter(filt)
        cold = cold.filter(filt)
    posts = sorted(
        list(hot[:200]) + list(cold[:200]),
        key=lambda p: p.created_at,
        reverse=True,
    )[:200]
    return render(request, "platform_admin/posts.html", {"posts": posts, "q": q})


@superadmin_required
@require_http_methods(["GET", "POST"])
def post_edit(request, pk):
    post = get_post_by_id(pk)
    if post is None:
        raise Http404
    form_class = (
        ArchivedPostAdminForm if isinstance(post, ArchivedPost) else PostAdminForm
    )
    form = form_class(request.POST or None, instance=post)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Пост обновлён.")
        return redirect("platform_admin:posts")
    return render(request, "platform_admin/post_edit.html", {"form": form, "post": post})


@superadmin_required
@require_POST
def post_delete(request, pk):
    post = get_post_by_id(pk)
    if post is None:
        raise Http404
    post.delete()
    messages.success(request, "Пост удалён.")
    return redirect("platform_admin:posts")


@superadmin_required
@require_POST
def post_toggle_hide(request, pk):
    post = get_post_by_id(pk)
    if post is None:
        raise Http404
    post.is_hidden = not post.is_hidden
    post.save(update_fields=["is_hidden"])
    messages.success(request, "Пост скрыт." if post.is_hidden else "Пост снова виден.")
    return redirect("platform_admin:posts")


@superadmin_required
def comment_list(request):
    hot = list(
        Comment.objects.select_related("author", "post").order_by("-created_at")[:200]
    )
    cold = list(
        ArchivedComment.objects.select_related("author", "post").order_by("-created_at")[
            :200
        ]
    )
    comments = sorted(hot + cold, key=lambda c: c.created_at, reverse=True)[:200]
    return render(request, "platform_admin/comments.html", {"comments": comments})


@superadmin_required
@require_POST
def comment_delete(request, pk):
    comment = _get_comment_by_id(pk)
    if comment is None:
        raise Http404
    comment.delete()
    messages.success(request, "Комментарий удалён.")
    return redirect("platform_admin:comments")


@superadmin_required
@require_POST
def comment_toggle_hide(request, pk):
    comment = _get_comment_by_id(pk)
    if comment is None:
        raise Http404
    comment.is_hidden = not comment.is_hidden
    comment.save(update_fields=["is_hidden"])
    messages.success(
        request,
        "Комментарий скрыт." if comment.is_hidden else "Комментарий снова виден.",
    )
    return redirect("platform_admin:comments")


@superadmin_required
def database_metrics(request):
    run_bench = request.GET.get("benchmark", "1") != "0"
    try:
        iterations = int(request.GET.get("iterations", "200"))
    except ValueError:
        iterations = 200
    metrics = db_metrics.collect_all(run_benchmark=run_bench, iterations=iterations)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.GET.get("format") == "json":
        return JsonResponse(metrics)
    return render(request, "platform_admin/database.html", {"metrics": metrics, "iterations": iterations})


@superadmin_required
def backup_list(request):
    if DatabaseBackup.objects.filter(
        status=DatabaseBackup.Status.PENDING,
        file_size=0,
    ).exists():
        services._resync_backup_registry()
    backups = DatabaseBackup.objects.select_related("created_by").all()[:100]
    return render(
        request,
        "platform_admin/backups.html",
        {
            "backups": backups,
            "maintenance": MaintenanceSettings.get_solo(),
        },
    )


@superadmin_required
@require_POST
def backup_create(request):
    note = request.POST.get("note", "")
    backup = services.create_database_backup(user=request.user, note=note)
    if backup.status == DatabaseBackup.Status.SUCCESS:
        messages.success(request, f"Бэкап создан: {backup.file_name}")
    else:
        messages.error(request, f"Ошибка бэкапа: {backup.error_message}")
    return redirect("platform_admin:backups")


@superadmin_required
def backup_download(request, pk):
    backup = get_object_or_404(DatabaseBackup, pk=pk)
    path = Path(backup.file_path)
    if not path.exists():
        raise Http404("Файл не найден")
    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name)


@superadmin_required
@require_POST
def backup_upload(request):
    uploaded = request.FILES.get("backup_file")
    note = request.POST.get("note", "")
    if not uploaded:
        messages.error(request, "Выберите ZIP-файл бэкапа")
        return redirect("platform_admin:backups")
    try:
        backup = services.register_uploaded_backup(
            user=request.user,
            uploaded_file=uploaded,
            note=note,
        )
        messages.success(request, f"Бэкап загружен на сервер: {backup.file_name}")
    except Exception as exc:
        messages.error(request, f"Ошибка загрузки: {exc}")
    return redirect("platform_admin:backups")


@superadmin_required
@require_POST
def backup_restore(request, pk):
    backup = get_object_or_404(DatabaseBackup, pk=pk)
    mode = request.POST.get("mode", "auto")
    confirm = request.POST.get("confirm", "")
    if confirm != "RESTORE":
        messages.error(request, "Для восстановления введите подтверждение: RESTORE")
        return redirect("platform_admin:backups")
    try:
        result = services.restore_database_backup(user=request.user, backup=backup, mode=mode)
        safety_id = result.get("safety_backup_id")
        safety_note = f"Страховочный бэкап #{safety_id}. " if safety_id else ""
        messages.success(
            request,
            f"Данные восстановлены ({result['method']}). {safety_note}{result['detail']}",
        )
    except Exception as exc:
        messages.error(request, f"Ошибка восстановления: {exc}")
    return redirect("platform_admin:backups")


@superadmin_required
@require_POST
def backup_delete(request, pk):
    backup = get_object_or_404(DatabaseBackup, pk=pk)
    name = backup.file_name
    try:
        services.delete_database_backup(user=request.user, backup=backup)
        messages.success(request, f"Бэкап удалён: {name}")
    except Exception as exc:
        messages.error(request, f"Ошибка удаления: {exc}")
    return redirect("platform_admin:backups")


@superadmin_required
def audit_list(request):
    q = sanitize_search_query(request.GET.get("q"))
    action = sanitize_search_query(request.GET.get("action"), max_length=64)
    logs = AuditLog.objects.select_related("actor").all()
    if q:
        logs = logs.filter(
            Q(message__icontains=q)
            | Q(actor_username__icontains=q)
            | Q(object_repr__icontains=q)
            | Q(path__icontains=q)
        )
    if action:
        logs = logs.filter(action=action)
    return render(
        request,
        "platform_admin/audit.html",
        {
            "logs": logs[:300],
            "q": q,
            "action": action,
            "action_choices": AuditLog.Action.choices,
        },
    )


@superadmin_required
def archive_list(request):
    archives = DataArchive.objects.select_related("created_by").all()[:100]
    archived_posts = (
        ArchivedPost.objects.select_related("author", "community")
        .order_by("-archived_at")[:50]
    )
    return render(
        request,
        "platform_admin/archives.html",
        {
            "archives": archives,
            "archived_posts": archived_posts,
            "maintenance": MaintenanceSettings.get_solo(),
        },
    )


@superadmin_required
@require_POST
def archive_run(request):
    days = request.POST.get("days") or None
    try:
        days_int = int(days) if days else None
    except ValueError:
        days_int = None
    note = request.POST.get("note", "")
    result = maintenance.archive_old_content(
        older_than_days=days_int,
        user=request.user,
        is_automatic=False,
        note=note,
    )
    if result.status == DataArchive.Status.SUCCESS:
        messages.success(
            request,
            f"Архив создан: {result.posts_count} постов, {result.comments_count} комментариев.",
        )
    else:
        messages.error(request, f"Ошибка архивации: {result.error_message}")
    return redirect("platform_admin:archives")


@superadmin_required
def archive_download(request, pk):
    archive = get_object_or_404(DataArchive, pk=pk)
    path = Path(archive.file_path)
    if not path.exists():
        raise Http404("Файл архива не найден")
    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name or archive.file_name)


@superadmin_required
@require_POST
def post_unarchive(request, pk):
    archived = get_object_or_404(ArchivedPost, pk=pk)
    restore_post_from_archive(archived)
    messages.success(request, "Пост возвращён.")
    return redirect("platform_admin:archives")


@superadmin_required
@require_http_methods(["GET", "POST"])
def maintenance_settings(request):
    cfg = MaintenanceSettings.get_solo()
    form = MaintenanceSettingsForm(request.POST or None, instance=cfg)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Настройки обслуживания сохранены.")
        return redirect("platform_admin:maintenance")
    return render(
        request,
        "platform_admin/maintenance.html",
        {"form": form, "maintenance": cfg},
    )


@superadmin_required
@require_POST
def maintenance_run_now(request):
    kind = request.POST.get("kind", "all")
    cfg = MaintenanceSettings.get_solo()
    if kind in {"backup", "all"}:
        backup = maintenance.create_system_backup(
            note=f"manual-by-{request.user.username}",
            is_automatic=False,
        )
        cfg.last_auto_backup_at = backup.finished_at
        cfg.save(update_fields=["last_auto_backup_at", "updated_at"])
        if backup.status == DatabaseBackup.Status.SUCCESS:
            messages.success(request, f"Бэкап создан: {backup.file_name}")
        else:
            messages.error(request, f"Ошибка бэкапа: {backup.error_message}")
    if kind in {"archive", "all"}:
        archive = maintenance.archive_old_content(user=request.user, is_automatic=False)
        cfg.last_auto_archive_at = archive.created_at
        cfg.save(update_fields=["last_auto_archive_at", "updated_at"])
        if archive.status == DataArchive.Status.SUCCESS:
            messages.success(
                request,
                f"Архив: {archive.posts_count} постов, {archive.comments_count} комментариев.",
            )
        else:
            messages.error(request, f"Ошибка архивации: {archive.error_message}")
    return redirect("platform_admin:maintenance")
