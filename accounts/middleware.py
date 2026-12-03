from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin

from .presence import touch_presence


class PresenceMiddleware(MiddlewareMixin):
    def process_request(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not getattr(user, "is_blocked", False):
            touch_presence(user)


class BlockedUserMiddleware(MiddlewareMixin):
    ALLOWED_URL_NAMES = {
        "accounts:blocked",
        "accounts:logout",
    }

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        if not getattr(user, "is_blocked", False):
            return None

        match = getattr(request, "resolver_match", None)
        if match is not None:
            url_name = f"{match.app_name}:{match.url_name}" if match.app_name else match.url_name
            if url_name in self.ALLOWED_URL_NAMES:
                return None

        path = request.path or ""
        if path.startswith(("/static/", "/media/")):
            return None

        return redirect("accounts:blocked")
