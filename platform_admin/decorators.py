from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect


def superadmin_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect("accounts:login")
        if not (user.is_superuser or user.has_capability("can_manage_roles")):
            messages.error(request, "Недостаточно прав.")
            return redirect("home")
        return view_func(request, *args, **kwargs)

    return _wrapped
