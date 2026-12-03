from django.shortcuts import redirect, render

from accounts.permissions import user_can_use_app


def home(request):
    user = request.user
    if user.is_authenticated:
        if user_can_use_app(user) or user.is_superuser:
            return redirect("posts:feed")
        if not user.is_email_confirmed:
            return redirect("accounts:confirm_email")
        return redirect("accounts:verification")
    return render(request, "home.html")
