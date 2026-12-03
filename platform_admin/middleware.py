
from __future__ import annotations

from django.urls import resolve
from django.utils.deprecation import MiddlewareMixin

from .audit import ACTION_MAP, log_action, should_audit_request
from .models import AuditLog


class AuditMiddleware(MiddlewareMixin):

    def process_response(self, request, response):
        try:
            if not should_audit_request(request):
                return response
            if response.status_code >= 500:
                return response

            user = getattr(request, "user", None)
            if not user or not user.is_authenticated:

                match = None
                try:
                    match = resolve(request.path_info)
                except Exception:
                    return response
                url_name = f"{match.app_name}:{match.url_name}" if match.app_name else match.url_name
                if url_name not in {"accounts:login", "accounts:register"}:
                    return response

            match = resolve(request.path_info)
            url_name = f"{match.app_name}:{match.url_name}" if getattr(match, "app_name", None) else match.url_name
            action, label = ACTION_MAP.get(url_name, (AuditLog.Action.OTHER, f"Действие: {url_name}"))

            object_id = ""
            if match.kwargs:
                object_id = str(match.kwargs.get("pk") or match.kwargs.get("slug") or "")

            actor = user if user and user.is_authenticated else None

            if url_name == "accounts:login" and response.status_code in {200, 302}:
                actor = getattr(request, "user", None) if getattr(request, "user", None) and request.user.is_authenticated else actor

            log_action(
                actor=actor if actor and getattr(actor, "is_authenticated", False) else None,
                action=action,
                message=label,
                object_type=match.url_name or "",
                object_id=object_id,
                object_repr=url_name,
                details={
                    "status_code": response.status_code,
                    "url_name": url_name,
                },
                request=request,
            )
        except Exception:

            pass
        return response


class MaintenanceTickMiddleware(MiddlewareMixin):

    _counter = 0

    def process_request(self, request):
        MaintenanceTickMiddleware._counter += 1
        if MaintenanceTickMiddleware._counter % 25 != 0:
            return None
        try:
            import threading

            from .maintenance import maybe_run_scheduled_tasks


            threading.Thread(
                target=maybe_run_scheduled_tasks,
                name="maintenance-tick",
                daemon=True,
            ).start()
        except Exception:
            pass
        return None