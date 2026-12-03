from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods, require_POST

from .forms import (
    ConfirmEmailForm,
    LoginForm,
    ProfileForm,
    RegisterForm,
    VerificationForm,
    VerificationReviewForm,
)
from .models import User, VerificationRequest
from .permissions import user_can_use_app
from .presence import clear_presence, touch_presence
from .tokens import clear_jwt_cookies, set_jwt_cookies
from . import services


def _post_auth_redirect(user):
    if getattr(user, "is_blocked", False):
        return "accounts:blocked"
    if user_can_use_app(user) or user.is_superuser:
        return "posts:feed"
    if not user.is_email_confirmed:
        return "accounts:confirm_email"
    return "accounts:verification"


class UserLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm

    def get_success_url(self):
        return reverse_lazy(_post_auth_redirect(self.request.user))

    def form_valid(self, form):
        response = super().form_valid(form)
        if not getattr(self.request.user, "is_blocked", False):
            set_jwt_cookies(response, self.request.user)
            touch_presence(self.request.user, force=True)
        else:
            clear_jwt_cookies(response)
        return response


@login_required
def blocked_account(request):
    user = request.user
    if not user.is_blocked:
        return redirect(_post_auth_redirect(user))
    return render(
        request,
        "accounts/blocked.html",
        {"block_reason": user.block_reason or "не указана"},
    )


class UserLogoutView(LogoutView):
    next_page = reverse_lazy("home")

    def dispatch(self, request, *args, **kwargs):
        user = request.user if request.user.is_authenticated else None
        response = super().dispatch(request, *args, **kwargs)
        if user is not None:
            clear_presence(user)
        clear_jwt_cookies(response)
        return response


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect(_post_auth_redirect(request.user))
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        user, code, email_sent = services.register_user(
            email=data["email"],
            username=data["username"],
            password=data["password1"],
        )
        login(request, user)
        if email_sent:
            request.session.pop("email_confirm_code", None)
            messages.success(request, "Аккаунт создан. Код отправлен на почту.")
        else:
            request.session["email_confirm_code"] = code.code
            messages.warning(
                request,
                "Аккаунт создан, но письмо не ушло. Код показан на следующей странице.",
            )
        response = redirect("accounts:confirm_email")
        set_jwt_cookies(response, user)
        touch_presence(user, force=True)
        return response
    return render(request, "accounts/register.html", {"form": form})


@login_required
@require_POST
def presence_ping(request):
    touch_presence(request.user, force=True)
    return JsonResponse({"ok": True, "is_online": request.user.is_online})


@login_required
@require_http_methods(["GET", "POST"])
def confirm_email(request):
    if request.user.is_email_confirmed:
        messages.info(request, "Email уже подтверждён.")
        return redirect("accounts:verification")
    form = ConfirmEmailForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.confirm_email(user=request.user, code=form.cleaned_data["code"])
            request.session.pop("email_confirm_code", None)
            messages.success(request, "Почта подтверждена. Дальше — верификация.")
            return redirect("accounts:verification")
        except ValueError as exc:
            form.add_error("code", str(exc))
    return render(
        request,
        "accounts/confirm_email.html",
        {
            "form": form,
            "fallback_code": request.session.get("email_confirm_code"),
        },
    )


@login_required
@require_POST
def resend_email_code(request):
    from .models import EmailConfirmationCode

    if request.user.is_email_confirmed:
        messages.info(request, "Email уже подтверждён.")
        return redirect("accounts:verification")
    code = EmailConfirmationCode.issue_for(request.user)
    email_sent = services.send_confirmation_email(request.user, code)
    if email_sent:
        request.session.pop("email_confirm_code", None)
        messages.success(request, "Новый код отправлен на почту.")
    else:
        request.session["email_confirm_code"] = code.code
        messages.warning(request, "Письмо не ушло. Код показан на странице.")
    return redirect("accounts:confirm_email")


@login_required
@require_http_methods(["GET", "POST"])
def verification(request):
    if not request.user.is_email_confirmed:
        return redirect("accounts:confirm_email")
    if request.user.is_identity_verified:
        messages.info(request, "Вы уже верифицированы.")
        return redirect("posts:feed")
    form = VerificationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            services.submit_verification(
                user=request.user,
                full_name=data["full_name"],
                passport_series=data["passport_series"],
                passport_number=data["passport_number"],
                birth_date=data["birth_date"].isoformat(),
                issued_by=data["issued_by"],
                issue_date=data["issue_date"].isoformat(),
                department_code=data.get("department_code") or "",
            )
            messages.success(request, "Заявка на верификацию отправлена.")
            return redirect("accounts:profile")
        except ValueError as exc:
            messages.error(request, str(exc))
    return render(request, "accounts/verification.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def profile_edit(request):
    profile = getattr(request.user, "profile", None)
    initial = {
        "nickname": request.user.nickname,
        "bio": profile.bio if profile else "",
    }
    form = ProfileForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        services.update_profile(
            user=request.user,
            nickname=data.get("nickname"),
            bio=data.get("bio"),
            avatar=data.get("avatar"),
            background=data.get("background"),
            clear_avatar=data.get("clear_avatar", False),
            clear_background=data.get("clear_background", False),
        )
        messages.success(request, "Профиль обновлён.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile_edit.html", {"form": form, "profile": profile})


@login_required
def profile_detail(request, username=None):
    if username:
        user = get_object_or_404(User.objects.select_related("profile", "role"), username=username)
    else:
        user = request.user
    from .models import Profile
    from posts import archive as archive_ops
    from posts import services as post_services
    from posts.models import ArchivedLike, Like, Post as PostModel

    Profile.objects.get_or_create(user=user)
    before = (request.GET.get("before") or "").strip() or None
    personal_posts = post_services.annotate_can_delete(
        request.user,
        archive_ops.personal_posts_merged(user, limit=50, before=before),
    )
    has_more = False
    if personal_posts:
        has_more = archive_ops.has_older_personal(user, personal_posts[-1].created_at)
    liked_ids = set()
    hot_ids = [p.id for p in personal_posts if isinstance(p, PostModel)]
    cold_ids = [p.id for p in personal_posts if not isinstance(p, PostModel)]
    if hot_ids:
        liked_ids.update(
            Like.objects.filter(user=request.user, post_id__in=hot_ids).values_list(
                "post_id", flat=True
            )
        )
    if cold_ids:
        liked_ids.update(
            ArchivedLike.objects.filter(user=request.user, post_id__in=cold_ids).values_list(
                "post_id", flat=True
            )
        )

    from communities.models import Community

    user_communities = list(
        Community.objects.filter(Q(owner=user) | Q(memberships__user=user))
        .distinct()
        .order_by("name")[:40]
    )

    can_block = services.can_block_user(actor=request.user, target=user)
    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": user,
            "personal_posts": personal_posts,
            "liked_ids": liked_ids,
            "user_communities": user_communities,
            "has_more": has_more,
            "next_before": personal_posts[-1].created_at.isoformat() if personal_posts and has_more else "",
            "can_block_profile_user": can_block,
        },
    )


@login_required
@require_POST
def user_block(request, username):
    target = get_object_or_404(User.objects.select_related("role"), username=username)
    reason = (request.POST.get("reason") or "").strip()
    try:
        services.block_user(actor=request.user, target=target, reason=reason)
        messages.success(request, f"Пользователь @{target.username} заблокирован.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    return redirect("accounts:user_profile", username=target.username)


@login_required
@require_POST
def user_unblock(request, username):
    target = get_object_or_404(User.objects.select_related("role"), username=username)
    try:
        services.unblock_user(actor=request.user, target=target)
        messages.success(request, f"Пользователь @{target.username} разблокирован.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    return redirect("accounts:user_profile", username=target.username)


@login_required
def verification_queue(request):
    if not request.user.has_capability("can_review_verification"):
        messages.error(request, "Недостаточно прав.")
        return redirect("home")
    pending = VerificationRequest.objects.filter(
        status=VerificationRequest.Status.PENDING
    ).select_related("user", "personal_data")
    return render(request, "accounts/verification_queue.html", {"pending": pending})


@login_required
@require_http_methods(["GET", "POST"])
def verification_review(request, pk):
    if not request.user.has_capability("can_review_verification"):
        messages.error(request, "Недостаточно прав.")
        return redirect("home")
    obj = get_object_or_404(
        VerificationRequest.objects.select_related("user", "personal_data"),
        pk=pk,
    )
    form = VerificationReviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.review_verification(
                request_obj=obj,
                reviewer=request.user,
                approve=form.cleaned_data.get("approve", False),
                comment=form.cleaned_data.get("comment", ""),
            )
            messages.success(request, "Заявка обработана.")
            return redirect("accounts:verification_queue")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
    return render(
        request,
        "accounts/verification_review.html",
        {"form": form, "item": obj, "personal": obj.personal_data},
    )


def require_verified(view_func):
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not user_can_use_app(request.user):
            if not request.user.is_email_confirmed:
                messages.warning(request, "Подтвердите email.")
                return redirect("accounts:confirm_email")
            messages.warning(request, "Пройдите верификацию.")
            return redirect("accounts:verification")
        return view_func(request, *args, **kwargs)

    return _wrapped
