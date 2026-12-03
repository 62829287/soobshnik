
from __future__ import annotations

import time
from typing import Any

from django.conf import settings
from django.db import connection, transaction

from config.sql_security import fetchall_dicts as _fetchall_dicts
from config.sql_security import fetchone_dict as _fetchone_dict


def _ms(seconds: float) -> float:
    return round(seconds * 1000, 3)


def collect_database_overview() -> dict[str, Any]:
    db = settings.DATABASES["default"]
    overview = {
        "engine": db.get("ENGINE", ""),
        "name": db.get("NAME", ""),
        "host": db.get("HOST", ""),
        "port": db.get("PORT", ""),
        "user": db.get("USER", ""),
    }
    try:
        version = _fetchone_dict("SELECT version() AS version")
        overview["version"] = version["version"] if version else "—"
        size = _fetchone_dict("SELECT pg_size_pretty(pg_database_size(current_database())) AS size")
        overview["size"] = size["size"] if size else "—"
        overview["database"] = _fetchone_dict("SELECT current_database() AS name")["name"]
    except Exception as exc:
        overview["error"] = str(exc)
    return overview


def collect_stat_database() -> dict[str, Any]:
    row = _fetchone_dict(
        """
        SELECT
            numbackends,
            xact_commit,
            xact_rollback,
            blks_read,
            blks_hit,
            tup_returned,
            tup_fetched,
            tup_inserted,
            tup_updated,
            tup_deleted,
            conflicts,
            temp_files,
            temp_bytes,
            deadlocks,
            checksum_failures,
            stats_reset
        FROM pg_stat_database
        WHERE datname = current_database()
        """
    )
    if not row:
        return {}
    reads = int(row.get("blks_read") or 0)
    hits = int(row.get("blks_hit") or 0)
    total = reads + hits
    row["cache_hit_ratio"] = round((hits / total) * 100, 2) if total else 100.0
    row["temp_bytes_pretty"] = _pretty_bytes(int(row.get("temp_bytes") or 0))
    return row


def collect_activity() -> list[dict[str, Any]]:
    return _fetchall_dicts(
        """
        SELECT
            pid,
            usename,
            application_name,
            client_addr::text AS client_addr,
            state,
            wait_event_type,
            wait_event,
            LEFT(query, 160) AS query,
            EXTRACT(EPOCH FROM (now() - query_start)) AS query_seconds
        FROM pg_stat_activity
        WHERE datname = current_database()
        ORDER BY query_start NULLS LAST
        LIMIT 30
        """
    )


def collect_table_stats() -> list[dict[str, Any]]:
    rows = _fetchall_dicts(
        """
        SELECT
            schemaname,
            relname AS table_name,
            seq_scan,
            seq_tup_read,
            idx_scan,
            idx_tup_fetch,
            n_tup_ins,
            n_tup_upd,
            n_tup_del,
            n_live_tup,
            n_dead_tup,
            pg_size_pretty(pg_total_relation_size(quote_ident(schemaname)||'.'||quote_ident(relname))) AS total_size
        FROM pg_stat_user_tables
        ORDER BY pg_total_relation_size(quote_ident(schemaname)||'.'||quote_ident(relname)) DESC
        LIMIT 25
        """
    )
    for row in rows:
        seq = int(row.get("seq_scan") or 0)
        idx = int(row.get("idx_scan") or 0)
        total = seq + idx
        row["index_usage_pct"] = round((idx / total) * 100, 2) if total else 0.0
    return rows


def run_speed_benchmarks(iterations: int = 200) -> dict[str, Any]:
    iterations = max(50, min(int(iterations), 2000))
    results: dict[str, Any] = {"iterations": iterations}

    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TEMP TABLE IF NOT EXISTS soobshchnik_speed_probe (
                id SERIAL PRIMARY KEY,
                payload TEXT NOT NULL,
                touch INT NOT NULL DEFAULT 0
            ) ON COMMIT PRESERVE ROWS
            """
        )
        cursor.execute("TRUNCATE soobshchnik_speed_probe RESTART IDENTITY")


        started = time.perf_counter()
        for i in range(iterations):
            cursor.execute(
                "INSERT INTO soobshchnik_speed_probe(payload, touch) VALUES (%s, %s)",
                [f"row-{i}", i],
            )
        write_s = time.perf_counter() - started
        results["write"] = {
            "operation": "INSERT",
            "total_ms": _ms(write_s),
            "avg_ms": _ms(write_s / iterations),
            "ops_per_sec": round(iterations / write_s, 1) if write_s else 0,
        }


        started = time.perf_counter()
        for i in range(1, iterations + 1):
            cursor.execute(
                "SELECT payload FROM soobshchnik_speed_probe WHERE id = %s",
                [i],
            )
            cursor.fetchone()
        read_s = time.perf_counter() - started
        results["read"] = {
            "operation": "SELECT by PK",
            "total_ms": _ms(read_s),
            "avg_ms": _ms(read_s / iterations),
            "ops_per_sec": round(iterations / read_s, 1) if read_s else 0,
        }


        started = time.perf_counter()
        for _ in range(max(20, iterations // 10)):
            cursor.execute(
                """
                SELECT COUNT(*), MAX(touch), MIN(touch)
                FROM soobshchnik_speed_probe
                WHERE MOD(touch, 2) = 0
                """
            )
            cursor.fetchone()
        select_s = time.perf_counter() - started
        select_iters = max(20, iterations // 10)
        results["select"] = {
            "operation": "SELECT aggregate/filter",
            "total_ms": _ms(select_s),
            "avg_ms": _ms(select_s / select_iters),
            "ops_per_sec": round(select_iters / select_s, 1) if select_s else 0,
            "iterations": select_iters,
        }


        started = time.perf_counter()
        for i in range(1, iterations + 1):
            cursor.execute(
                "UPDATE soobshchnik_speed_probe SET touch = touch + 1 WHERE id = %s",
                [i],
            )
        update_s = time.perf_counter() - started
        results["update"] = {
            "operation": "UPDATE",
            "total_ms": _ms(update_s),
            "avg_ms": _ms(update_s / iterations),
            "ops_per_sec": round(iterations / update_s, 1) if update_s else 0,
        }


        started = time.perf_counter()
        cursor.execute("DELETE FROM soobshchnik_speed_probe")
        delete_s = time.perf_counter() - started
        results["delete"] = {
            "operation": "DELETE all",
            "total_ms": _ms(delete_s),
            "rows": iterations,
        }

    return results


def collect_all(*, run_benchmark: bool = True, iterations: int = 200) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "overview": collect_database_overview(),
        "stat_database": {},
        "activity": [],
        "tables": [],
        "benchmark": None,
        "errors": [],
    }
    try:
        payload["stat_database"] = collect_stat_database()
    except Exception as exc:
        payload["errors"].append(f"pg_stat_database: {exc}")
    try:
        payload["activity"] = collect_activity()
    except Exception as exc:
        payload["errors"].append(f"pg_stat_activity: {exc}")
    try:
        payload["tables"] = collect_table_stats()
    except Exception as exc:
        payload["errors"].append(f"pg_stat_user_tables: {exc}")
    if run_benchmark:
        try:
            with transaction.atomic():
                payload["benchmark"] = run_speed_benchmarks(iterations=iterations)
        except Exception as exc:
            payload["errors"].append(f"benchmark: {exc}")
    return payload


def _pretty_bytes(num: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num} B"
