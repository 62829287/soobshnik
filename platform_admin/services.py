from __future__ import annotations

import json
import os
import zipfile
from datetime import datetime
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import connection, connections, transaction
from django.utils import timezone

from accounts.models import User

from .models import DatabaseBackup

BACKUP_FORMAT_MARK = "SOOBSHCHNIK_DATA_BACKUP_V3"
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
BACKUP_REGISTRY_TABLE = "platform_admin_databasebackup"


def _list_public_tables() -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
            ORDER BY tablename
            """
        )
        return [row[0] for row in cursor.fetchall()]


def _list_dump_tables() -> list[str]:
    return [table for table in _list_public_tables() if table != BACKUP_REGISTRY_TABLE]


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table_columns(cursor, table: str) -> list[str]:
    cursor.execute(
        """
        SELECT a.attname
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relname = %s
          AND a.attnum > 0
          AND NOT a.attisdropped
        ORDER BY a.attnum
        """,
        [table],
    )
    return [row[0] for row in cursor.fetchall()]


def _sequence_resets(cursor) -> list[dict]:
    cursor.execute(
        """
        SELECT
            n.nspname || '.' || c.relname AS seq,
            tc.relname AS tbl,
            a.attname AS col
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_depend d ON d.objid = c.oid AND d.deptype IN ('a', 'i')
        JOIN pg_class tc ON tc.oid = d.refobjid
        JOIN pg_namespace tn ON tn.oid = tc.relnamespace
        JOIN pg_attribute a
            ON a.attrelid = tc.oid AND a.attnum = d.refobjsubid AND NOT a.attisdropped
        WHERE c.relkind = 'S' AND n.nspname = 'public' AND tn.nspname = 'public'
        ORDER BY 1
        """
    )
    return [{"seq": seq, "table": tbl, "column": col} for seq, tbl, col in cursor.fetchall()]


def _dump_zip(file_path: Path) -> None:
    tables = _list_dump_tables()
    with zipfile.ZipFile(file_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        with connection.cursor() as cursor:
            columns_map = {table: _table_columns(cursor, table) for table in tables}
            sequences = [
                item
                for item in _sequence_resets(cursor)
                if item["table"] != BACKUP_REGISTRY_TABLE
            ]
            meta = {
                "format": BACKUP_FORMAT_MARK,
                "generated_at": timezone.now().isoformat(),
                "tables": tables,
                "columns": columns_map,
                "sequences": sequences,
            }
            zf.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))

            for table in tables:
                buffer = StringIO()
                cursor.copy_expert(
                    f"COPY {_quote_ident(table)} TO STDOUT WITH (FORMAT csv, NULL '\\N')",
                    buffer,
                )
                zf.writestr(f"tables/{table}.csv", buffer.getvalue())


def _resync_backup_registry() -> None:
    backup_dir = Path(settings.BACKUP_DIR)
    backup_dir.mkdir(parents=True, exist_ok=True)
    DatabaseBackup.objects.all().delete()

    for zip_path in sorted(backup_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime):
        if not _is_v3_backup(zip_path):
            continue
        DatabaseBackup.objects.create(
            created_by=None,
            file_name=zip_path.name,
            file_path=str(zip_path.resolve()),
            file_size=zip_path.stat().st_size,
            status=DatabaseBackup.Status.SUCCESS,
            note="файл на диске",
            is_automatic=zip_path.name.startswith("soobshchnik_auto_"),
            finished_at=timezone.now(),
        )


def create_database_backup(*, user: User | None, note: str = "", is_automatic: bool = False) -> DatabaseBackup:
    if user is not None and not user.has_capability("can_manage_backups"):
        raise PermissionError("Недостаточно прав для создания бэкапа")
    if user is None and not is_automatic:
        raise PermissionError("Недостаточно прав для создания бэкапа")

    backup_dir = Path(settings.BACKUP_DIR)
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    prefix = "auto_" if is_automatic else ""
    file_name = f"soobshchnik_{prefix}{stamp}.zip"
    file_path = backup_dir / file_name
    if file_path.exists():
        file_name = f"soobshchnik_{prefix}{stamp}_{os.getpid()}.zip"
        file_path = backup_dir / file_name

    try:
        connections.close_all()
        _dump_zip(file_path)
        record = DatabaseBackup.objects.create(
            created_by=user,
            file_name=file_name,
            file_path=str(file_path.resolve()),
            file_size=file_path.stat().st_size,
            status=DatabaseBackup.Status.SUCCESS,
            note=note,
            is_automatic=is_automatic,
            finished_at=timezone.now(),
        )
    except Exception as exc:
        file_path.unlink(missing_ok=True)
        record = DatabaseBackup.objects.create(
            created_by=user,
            file_name=file_name,
            file_path=str(file_path),
            file_size=0,
            status=DatabaseBackup.Status.FAILED,
            note=note,
            is_automatic=is_automatic,
            error_message=str(exc)[:2000],
            finished_at=timezone.now(),
        )
    finally:
        connections.close_all()
    return record


def register_uploaded_backup(*, user: User, uploaded_file: UploadedFile, note: str = "") -> DatabaseBackup:
    if not user.has_capability("can_manage_backups"):
        raise PermissionError("Недостаточно прав для загрузки бэкапа")

    original = (uploaded_file.name or "upload.zip").strip()
    if not original.lower().endswith(".zip"):
        raise ValueError("Нужен файл .zip нового формата бэкапа")
    if uploaded_file.size and uploaded_file.size > MAX_UPLOAD_BYTES:
        raise ValueError("Файл бэкапа слишком большой (лимит 100 МБ)")

    backup_dir = Path(settings.BACKUP_DIR)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    file_name = f"upload_{stamp}.zip"
    file_path = backup_dir / file_name
    if file_path.exists():
        file_name = f"upload_{stamp}_{os.getpid()}.zip"
        file_path = backup_dir / file_name

    try:
        with file_path.open("wb") as out:
            for chunk in uploaded_file.chunks():
                out.write(chunk)
        if file_path.stat().st_size > MAX_UPLOAD_BYTES:
            raise ValueError("Файл бэкапа слишком большой (лимит 100 МБ)")
        if not _is_v3_backup(file_path):
            raise ValueError(
                "Неверный формат. Загрузите ZIP-бэкап, скачанный из этой панели."
            )
    except Exception:
        file_path.unlink(missing_ok=True)
        raise

    return DatabaseBackup.objects.create(
        created_by=user,
        file_name=file_name,
        file_path=str(file_path),
        file_size=file_path.stat().st_size,
        status=DatabaseBackup.Status.SUCCESS,
        note=note or f"загружен: {original}",
        is_automatic=False,
        finished_at=timezone.now(),
    )


def restore_database_backup(*, user: User, backup: DatabaseBackup, mode: str = "auto") -> dict:
    if not user.has_capability("can_manage_backups"):
        raise PermissionError("Недостаточно прав для восстановления")
    if backup.status != DatabaseBackup.Status.SUCCESS:
        raise ValueError("Можно восстанавливать только успешные бэкапы")

    zip_path = Path(backup.file_path)
    if zip_path.suffix.lower() != ".zip":
        raise ValueError(
            "Этот бэкап старого/опасного формата. Создайте новый бэкап (ZIP) и восстанавливайте его."
        )
    if not zip_path.exists():
        raise FileNotFoundError("Файл бэкапа не найден на диске")
    if not _is_v3_backup(zip_path):
        raise ValueError(
            "Этот бэкап старого/опасного формата. Создайте новый бэкап (ZIP) и восстанавливайте его."
        )

    if mode == "json":
        raise ValueError("JSON-восстановление отключено. Используйте ZIP-бэкап.")

    target_name = zip_path.name
    safety = create_database_backup(
        user=user,
        note=f"auto-before-restore:{target_name}",
    )
    if safety.status != DatabaseBackup.Status.SUCCESS:
        raise RuntimeError(f"Не удалось создать страховочный бэкап: {safety.error_message}")
    safety_name = Path(safety.file_path).name

    try:
        detail = _restore_zip(zip_path)
    except Exception as exc:
        safety_path = Path(settings.BACKUP_DIR) / safety_name
        if safety_path.exists() and _is_v3_backup(safety_path):
            try:
                _restore_zip(safety_path)
                raise RuntimeError(
                    f"Восстановление не удалось ({exc}). "
                    f"Откатили на страховочный бэкап {safety_name}."
                ) from exc
            except Exception as rollback_exc:
                raise RuntimeError(
                    f"Восстановление не удалось ({exc}). "
                    f"Откат тоже не удался ({rollback_exc}). "
                    "Накатите заново db/schema.sql и db/seed.sql."
                ) from rollback_exc
        raise

    restored = DatabaseBackup.objects.filter(file_name=target_name).first()
    safety_record = DatabaseBackup.objects.filter(file_name=safety_name).first()
    return {
        "method": "zip",
        "backup_id": restored.id if restored else None,
        "safety_backup_id": safety_record.id if safety_record else None,
        "detail": detail,
    }



def restore_uploaded_backup(*, user: User, uploaded_file: UploadedFile, note: str = "") -> dict:
    backup = register_uploaded_backup(user=user, uploaded_file=uploaded_file, note=note)
    return restore_database_backup(user=user, backup=backup, mode="zip")


def delete_database_backup(*, user: User, backup: DatabaseBackup) -> None:
    if not user.has_capability("can_manage_backups"):
        raise PermissionError("Недостаточно прав для удаления бэкапа")

    path = Path(backup.file_path)
    backup_root = Path(settings.BACKUP_DIR).resolve()
    try:
        resolved = path.resolve()
        if str(resolved).startswith(str(backup_root)) and resolved.exists():
            resolved.unlink(missing_ok=True)
    except OSError:
        pass

    backup.delete()


def _assert_backup_path(path: Path) -> Path:
    backup_root = Path(settings.BACKUP_DIR).resolve()
    resolved = path.resolve()
    if not str(resolved).startswith(str(backup_root)):
        raise PermissionError("Недопустимый путь к файлу бэкапа")
    if resolved.suffix.lower() != ".zip":
        raise ValueError("Разрешены только .zip бэкапы нового формата")
    return resolved


def _is_v3_backup(path: Path) -> bool:
    if not path.exists() or path.suffix.lower() != ".zip":
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            meta = json.loads(zf.read("meta.json").decode("utf-8"))
        return meta.get("format") == BACKUP_FORMAT_MARK
    except Exception:
        return False


def _restore_zip(zip_path: Path) -> str:
    zip_path = _assert_backup_path(zip_path)
    connections.close_all()

    with zipfile.ZipFile(zip_path, "r") as zf:
        meta = json.loads(zf.read("meta.json").decode("utf-8"))
        tables: list[str] = list(meta.get("tables") or [])
        columns_map: dict[str, list[str]] = meta.get("columns") or {}
        payloads: dict[str, str] = {}
        for table in tables:
            payloads[table] = zf.read(f"tables/{table}.csv").decode("utf-8")

    with transaction.atomic():
        with connection.cursor() as cursor:
            live_tables = _list_public_tables()
            for table in live_tables:
                cursor.execute(f"ALTER TABLE {_quote_ident(table)} DISABLE TRIGGER USER")

            if live_tables:
                joined = ", ".join(_quote_ident(t) for t in live_tables)
                cursor.execute(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE")

            for table in tables:
                if table == BACKUP_REGISTRY_TABLE:
                    continue
                if table not in live_tables:
                    continue
                cols = columns_map.get(table) or _table_columns(cursor, table)
                col_sql = ", ".join(_quote_ident(c) for c in cols)
                copy_sql = (
                    f"COPY {_quote_ident(table)} ({col_sql}) "
                    "FROM STDIN WITH (FORMAT csv, NULL '\\N')"
                )
                cursor.copy_expert(copy_sql, StringIO(payloads.get(table, "")))

            for item in meta.get("sequences") or []:
                if item.get("table") == BACKUP_REGISTRY_TABLE:
                    continue
                seq = item["seq"]
                tbl = item["table"]
                col = item["column"]
                cursor.execute(
                    f"SELECT setval(%s, COALESCE((SELECT MAX({_quote_ident(col)}) "
                    f"FROM {_quote_ident(tbl)}), 1), true)",
                    [seq],
                )

            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for table in live_tables:
                cursor.execute(f"ALTER TABLE {_quote_ident(table)} ENABLE TRIGGER USER")

    connections.close_all()
    _resync_backup_registry()
    return "Восстановлено из ZIP data-backup. Выйдите и войдите снова."
