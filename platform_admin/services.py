
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.utils import timezone

from accounts.models import User

from .models import DatabaseBackup


def _db_settings() -> dict:
    return settings.DATABASES["default"]


def _pg_env() -> dict:
    db = _db_settings()
    env = os.environ.copy()
    env["PGPASSWORD"] = str(db.get("PASSWORD") or "")
    return env


def _write_django_json(json_path: Path) -> None:
    buffer = StringIO()
    call_command("dumpdata", "--natural-foreign", "--natural-primary", stdout=buffer)
    json_path.write_text(buffer.getvalue(), encoding="utf-8")


def _dump_to_paths(file_path: Path, json_path: Path) -> None:
    db = _db_settings()
    pg_dump = shutil.which("pg_dump")
    if pg_dump:
        cmd = [
            pg_dump,
            "-h",
            str(db.get("HOST") or "127.0.0.1"),
            "-p",
            str(db.get("PORT") or "5432"),
            "-U",
            str(db.get("USER") or ""),
            "-d",
            str(db.get("NAME") or ""),
            "-F",
            "p",
            "--clean",
            "--if-exists",
            "-f",
            str(file_path),
        ]
        completed = subprocess.run(cmd, env=_pg_env(), capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr or completed.stdout or "pg_dump failed")
    else:
        file_path.write_text(
            "-- Сообщник+ backup marker\n"
            "-- Native SQL dump unavailable (pg_dump not found).\n"
            f"-- Use sibling JSON for restore: {json_path.name}\n"
            f"-- generated_at={timezone.now().isoformat()}\n",
            encoding="utf-8",
        )
    _write_django_json(json_path)


def create_database_backup(*, user: User, note: str = "", is_automatic: bool = False) -> DatabaseBackup:
    if not user.has_capability("can_manage_backups"):
        raise PermissionError("Недостаточно прав для создания бэкапа")

    backup_dir = Path(settings.BACKUP_DIR)
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_name = f"soobshchnik_{stamp}.sql"
    file_path = backup_dir / file_name
    json_path = file_path.with_suffix(".json")

    record = DatabaseBackup.objects.create(
        created_by=user,
        file_name=file_name,
        file_path=str(file_path),
        status=DatabaseBackup.Status.PENDING,
        note=note,
        is_automatic=is_automatic,
    )

    try:
        _dump_to_paths(file_path, json_path)
        record.file_size = file_path.stat().st_size if file_path.exists() else 0
        if json_path.exists():
            record.file_size += json_path.stat().st_size
        record.status = DatabaseBackup.Status.SUCCESS
        record.finished_at = timezone.now()
        record.save(update_fields=["file_size", "status", "finished_at"])
    except Exception as exc:
        record.status = DatabaseBackup.Status.FAILED
        record.error_message = str(exc)
        record.finished_at = timezone.now()
        record.save(update_fields=["status", "error_message", "finished_at"])
    return record


def restore_database_backup(*, user: User, backup: DatabaseBackup, mode: str = "auto") -> dict:
    if not user.has_capability("can_manage_backups"):
        raise PermissionError("Недостаточно прав для восстановления")
    if backup.status != DatabaseBackup.Status.SUCCESS:
        raise ValueError("Можно восстанавливать только успешные бэкапы")

    sql_path = Path(backup.file_path)
    json_path = sql_path.with_suffix(".json")
    if not sql_path.exists() and not json_path.exists():
        raise FileNotFoundError("Файлы бэкапа не найдены на диске")


    safety = create_database_backup(
        user=user,
        note=f"auto-before-restore#{backup.id}",
    )
    if safety.status != DatabaseBackup.Status.SUCCESS:
        raise RuntimeError(f"Не удалось создать страховочный бэкап: {safety.error_message}")

    chosen = mode
    if chosen == "auto":
        if _is_native_sql_dump(sql_path) and shutil.which("psql"):
            chosen = "sql"
        elif json_path.exists():
            chosen = "json"
        elif _is_native_sql_dump(sql_path):
            raise RuntimeError("Найден SQL-дамп, но psql недоступен. Установите PostgreSQL client tools.")
        else:
            raise RuntimeError("Нет подходящего файла для восстановления (.json или SQL-дамп)")

    if chosen == "sql":
        detail = _restore_via_psql(sql_path)
    elif chosen == "json":
        if not json_path.exists():
            raise FileNotFoundError("JSON-файл бэкапа отсутствует")
        detail = _restore_via_loaddata(json_path)
    else:
        raise ValueError("Неизвестный режим восстановления")

    return {
        "method": chosen,
        "backup_id": backup.id,
        "safety_backup_id": safety.id,
        "detail": detail,
    }


def _is_native_sql_dump(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 64:
        return False
    head = path.read_text(encoding="utf-8", errors="ignore")[:400].lower()
    if "use sibling json" in head or "dumpdata json wrapped" in head:
        return False
    return "postgresql" in head or "create table" in head or "copy " in head or "drop " in head


def _assert_backup_path(path: Path) -> Path:
    backup_root = Path(settings.BACKUP_DIR).resolve()
    resolved = path.resolve()
    if not str(resolved).startswith(str(backup_root)):
        raise PermissionError("Недопустимый путь к файлу бэкапа")
    if resolved.suffix.lower() not in {".sql", ".json"}:
        raise ValueError("Разрешены только .sql / .json бэкапы")
    return resolved


def _restore_via_psql(sql_path: Path) -> str:
    psql = shutil.which("psql")
    if not psql:
        raise RuntimeError("psql не найден")
    sql_path = _assert_backup_path(sql_path)
    db = _db_settings()
    cmd = [
        psql,
        "-h",
        str(db.get("HOST") or "127.0.0.1"),
        "-p",
        str(db.get("PORT") or "5432"),
        "-U",
        str(db.get("USER") or ""),
        "-d",
        str(db.get("NAME") or ""),
        "-v",
        "ON_ERROR_STOP=1",
        "-f",
        str(sql_path),
    ]
    completed = subprocess.run(cmd, env=_pg_env(), capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr or completed.stdout or "psql restore failed")
    return "Восстановлено через psql из SQL-дампа"


def _restore_via_loaddata(json_path: Path) -> str:
    json_path = _assert_backup_path(json_path)
    call_command("flush", interactive=False, allow_cascade=True)
    call_command("loaddata", str(json_path))
    return "Восстановлено через Django loaddata из JSON. Возможно потребуется повторный вход."
