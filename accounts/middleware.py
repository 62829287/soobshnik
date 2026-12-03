from django.utils.deprecation import MiddlewareMixin

from .presence import touch_presence


class PresenceMiddleware(MiddlewareMixin):
    def process_request(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            touch_presence(user)
