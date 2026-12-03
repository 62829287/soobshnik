
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from posts.models import Comment, Post

from .audit import log_action
from .models import AuditLog, DataArchive, DatabaseBackup, MaintenanceSettings
from . import services

_lock = threading.Lock()
_running = False


def create_system_backup(*, note: str = "auto-daily", is_automatic: bool = True) -> DatabaseBackup:
    backup_dir = Path(settings.BACKUP_DIR)
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = "auto_" if is_automatic else "manual_"
    file_name = f"soobshchnik_{prefix}{stamp}.sql"
    file_path = backup_dir / file_name
    json_path = file_path.with_suffix(".json")

    record = DatabaseBackup.objects.create(
        created_by=None,
        file_name=file_name,
        file_path=str(file_path),
        status=DatabaseBackup.Status.PENDING,
        note=note,
        is_automatic=is_automatic,
    )

    try:

        services._dump_to_paths(file_path, json_path)
        record.file_size = file_path.stat().st_size if file_path.exists() else 0
        if json_path.exists():
            record.file_size += json_path.stat().st_size
        record.status = DatabaseBackup.Status.SUCCESS
        record.finished_at = timezone.now()
        record.save(update_fields=["file_size", "status", "finished_at"])
        log_action(
            action=AuditLog.Action.BACKUP,
            message=f"Автобэкап: {file_name}" if is_automatic else f"Бэкап: {file_name}",
            object_type="DatabaseBackup",
            object_id=record.id,
            object_repr=file_name,
            details={"automatic": is_automatic, "note": note},
        )
    except Exception as exc:
        record.status = DatabaseBackup.Status.FAILED
        record.error_message = str(exc)
        record.finished_at = timezone.now()
        record.save(update_fields=["status", "error_message", "finished_at"])
    return record


def archive_old_content(
    *,
    older_than_days: int | None = None,
    user=None,
    is_automatic: bool = False,
    note: str = "",
) -> DataArchive:
    from posts.archive import move_post_to_archive

    settings_obj = MaintenanceSettings.get_solo()
    days = older_than_days if older_than_days is not None else settings_obj.archive_older_than_days
    days = max(1, int(days))
    cutoff = timezone.now() - timedelta(days=days)

    archive_dir = Path(settings.BACKUP_DIR) / "archives"
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_name = f"archive_{stamp}.json"
    file_path = archive_dir / file_name

    posts = list(
        Post.objects.filter(created_at__lt=cutoff)
        .select_related("author", "community")
        .prefetch_related("attachments", "comments", "likes")
        .order_by("id")
    )

    payload = {
        "archived_at": timezone.now().isoformat(),
        "older_than_days": days,
        "cutoff": cutoff.isoformat(),
        "moved_post_ids": [],
    }

    record = DataArchive(
        created_by=user if user and getattr(user, "pk", None) else None,
        older_than_days=days,
        note=note or (f"auto >{days}d" if is_automatic else f"manual >{days}d"),
        is_automatic=is_automatic,
        file_name=file_name,
        file_path=str(file_path),
    )

    moved_posts = 0
    moved_comments = 0
    try:
        for post in posts:
            comments_n = post.comments.count()
            payload["moved_post_ids"].append(post.id)
            move_post_to_archive(post)
            moved_posts += 1
            moved_comments += comments_n

        file_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        record.posts_count = moved_posts
        record.comments_count = moved_comments
        record.file_size = file_path.stat().st_size
        record.status = DataArchive.Status.SUCCESS
        record.save()

        log_action(
            actor=user,
            action=AuditLog.Action.ARCHIVE,
            message=(
                f"Перенос в архивные таблицы: {moved_posts} постов, "
                f"{moved_comments} комментариев (старше {days} дн.)"
            ),
            object_type="DataArchive",
            object_id=record.id,
            object_repr=file_name,
            details={
                "posts": moved_posts,
                "comments": moved_comments,
                "days": days,
                "automatic": is_automatic,
            },
        )
    except Exception as exc:
        record.status = DataArchive.Status.FAILED
        record.error_message = str(exc)
        record.posts_count = moved_posts
        record.comments_count = moved_comments
        record.save()
        if file_path.exists() and moved_posts == 0:
            try:
                file_path.unlink()
            except OSError:
                pass
    return record


def maybe_run_scheduled_tasks() -> dict:
    global _running
    if not _lock.acquire(blocking=False):
        return {"skipped": "busy"}
    try:
        if _running:
            return {"skipped": "busy"}
        _running = True
        return _run_due_tasks()
    finally:
        _running = False
        _lock.release()


def _run_due_tasks() -> dict:
    cfg = MaintenanceSettings.get_solo()
    now = timezone.now()
    result: dict = {"backup": None, "archive": None}

    if cfg.auto_backup_enabled:
        interval = timedelta(hours=max(1, cfg.auto_backup_interval_hours))
        due = cfg.last_auto_backup_at is None or (now - cfg.last_auto_backup_at) >= interval
        if due:
            backup = create_system_backup(note="scheduled-auto", is_automatic=True)
            cfg.last_auto_backup_at = timezone.now()
            cfg.save(update_fields=["last_auto_backup_at", "updated_at"])
            result["backup"] = {
                "id": backup.id,
                "status": backup.status,
                "file": backup.file_name,
            }

    if cfg.auto_archive_enabled:
        interval = timedelta(hours=max(1, cfg.auto_archive_interval_hours))
        due = cfg.last_auto_archive_at is None or (now - cfg.last_auto_archive_at) >= interval
        if due:
            archive = archive_old_content(is_automatic=True)
            cfg.last_auto_archive_at = timezone.now()
            cfg.save(update_fields=["last_auto_archive_at", "updated_at"])
            result["archive"] = {
                "id": archive.id,
                "status": archive.status,
                "posts": archive.posts_count,
                "comments": archive.comments_count,
            }

    return result
