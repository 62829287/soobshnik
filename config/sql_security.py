from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

from django.db import connection
from django.http import HttpRequest, HttpResponseBadRequest
from django.utils.deprecation import MiddlewareMixin

_SQLI_RE = re.compile(
    r"""(?ix)
    (
        \bunion\b[\s(]+\bselect\b
      | \bselect\b.+\bfrom\b.+\bwhere\b
      | \bdrop\b\s+\b(table|database|schema|view|index)\b
      | \btruncate\b\s+\btable\b
      | \binsert\b\s+\binto\b
      | \bdelete\b\s+\bfrom\b
      | \bupdate\b\s+\w+\s+\bset\b
      | \balter\b\s+\btable\b
      | \bexec(\s+|\s*\()
      | \bexecute\b\s*\(
      | \binformation_schema\b
      | \bpg_catalog\b
      | \bpg_sleep\s*\(
      | \bsleep\s*\(
      | \bbenchmark\s*\(
      | ;\s*(drop|delete|update|insert|alter|truncate|create)\b
      | --\s*$
      | /\*!?\s*
      | \bor\b\s+['"]?\d+['"]?\s*=\s*['"]?\d+
      | \bor\b\s+['"][^'"]*['"]\s*=\s*['"][^'"]*['"]
      | \band\b\s+['"]?\d+['"]?\s*=\s*['"]?\d+
      | '\s*or\s*'
      | '\s*;\s*
      | \bload_file\s*\(
      | \binto\s+(out|dump)file\b
      | \bcopy\b\s+\w+\s+\bfrom\b
    )
    """,
)

_SKIP_FIELDS = frozenset(
    {
        "csrfmiddlewaretoken",
        "password",
        "password1",
        "password2",
        "old_password",
        "new_password1",
        "new_password2",
        "body",
        "description",
        "bio",
        "message",
        "note",
        "change_message",
        "review_comment",
        "title",
        "full_name",
        "issued_by",
        "session_data",
    }
)

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def looks_like_sql_injection(value: str) -> bool:
    if not value or not isinstance(value, str):
        return False
    if len(value) > 4000:
        return True
    return bool(_SQLI_RE.search(value))


def sanitize_search_query(value: str | None, *, max_length: int = 100) -> str:
    text = (value or "").strip()
    text = _CONTROL_RE.sub("", text)
    if looks_like_sql_injection(text):
        return ""
    return text[:max_length]


def iter_request_values(request: HttpRequest) -> Iterable[tuple[str, str]]:
    for key, value in request.GET.items():
        yield key, value
    if request.method in {"POST", "PUT", "PATCH"}:
        for key, value in request.POST.items():
            if key.lower() in _SKIP_FIELDS:
                continue
            yield key, value


def find_sql_injection_in_request(request: HttpRequest) -> str | None:
    for key, value in iter_request_values(request):
        if looks_like_sql_injection(value):
            return key
    return None


def safe_execute(sql: str, params: Sequence[Any] | Mapping[str, Any] | None = None):
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("Пустой SQL запрещён")
    if "%(" not in sql and "%s" not in sql and params:
        raise ValueError("Параметры допустимы только с плейсхолдерами %s / %(name)s")
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor


def fetchone_dict(sql: str, params: Sequence[Any] | None = None) -> dict[str, Any] | None:
    with connection.cursor() as cursor:
        cursor.execute(sql, params or [])
        row = cursor.fetchone()
        if row is None:
            return None
        cols = [col[0] for col in cursor.description]
        return dict(zip(cols, row))


def fetchall_dicts(sql: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params or [])
        cols = [col[0] for col in cursor.description]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]


class SqlInjectionGuardMiddleware(MiddlewareMixin):
    def process_request(self, request: HttpRequest):
        bad_field = find_sql_injection_in_request(request)
        if bad_field is None:
            return None
        return HttpResponseBadRequest(
            "Запрос отклонён: обнаружены признаки SQL-инъекции.",
            content_type="text/plain; charset=utf-8",
        )
