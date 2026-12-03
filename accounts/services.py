
from __future__ import annotations

import json
import urllib.error
import urllib.request

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import (
    EmailConfirmationCode,
    PersonalData,
    Profile,
    Role,
    User,
    VerificationRequest,
)


def ensure_roles() -> None:
    Role.ensure_defaults()


def register_user(*, email: str, username: str, password: str) -> tuple[User, EmailConfirmationCode, bool]:
    with transaction.atomic():
        ensure_roles()
        member = Role.objects.get(code=settings.ROLE_MEMBER)
        user = User.objects.create_user(
            email=email,
            username=username,
            password=password,
            role=member,
            is_email_confirmed=False,
            is_identity_verified=False,
        )
        Profile.objects.get_or_create(user=user)
        code = EmailConfirmationCode.issue_for(user)
    email_sent = send_confirmation_email(user, code)
    return user, code, email_sent


def send_confirmation_email(user: User, code: EmailConfirmationCode) -> bool:
    expires = timezone.localtime(code.expires_at).strftime("%d.%m.%Y %H:%M")
    subject = f"Код подтверждения Сообщник+: {code.code}"
    text = (
        f"Здравствуйте, {user.display_name}!\n\n"
        f"Код подтверждения почты в Сообщник+: {code.code}\n"
        f"Действует до {expires}.\n\n"
        "Если вы не регистрировались — просто проигнорируйте письмо.\n"
    )
    html = f"""\
<div style="font-family:Segoe UI,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;color:#12202b">
  <h2 style="margin:0 0 12px;font-size:20px">Сообщник+</h2>
  <p style="margin:0 0 16px">Здравствуйте, {user.display_name}!</p>
  <p style="margin:0 0 8px">Код подтверждения почты:</p>
  <p style="margin:0 0 16px;font-size:28px;font-weight:700;letter-spacing:4px">{code.code}</p>
  <p style="margin:0 0 16px;color:#5b6b78;font-size:14px">Действует до {expires}.</p>
  <p style="margin:0;color:#5b6b78;font-size:13px">Если вы не регистрировались — проигнорируйте это письмо.</p>
</div>
"""
    print(f"[Сообщник+] Код подтверждения для {user.email}: {code.code}", flush=True)

    url = getattr(settings, "EMAIL_WEBHOOK_URL", "") or ""
    if not url:
        print("[Сообщник+] EMAIL_WEBHOOK_URL не задан", flush=True)
        return False

    payload = json.dumps(
        {
            "secret": getattr(settings, "EMAIL_WEBHOOK_SECRET", ""),
            "to": user.email,
            "subject": subject,
            "text": text,
            "html": html,
            "name": getattr(settings, "EMAIL_FROM_NAME", "Сообщник+"),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        data = json.loads(body) if body else {}
        if data.get("ok"):
            return True
        print(f"[Сообщник+] Webhook отказал: {body[:300]}", flush=True)
        return False
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        print(f"[Сообщник+] Webhook ошибка: {exc}", flush=True)
        return False


@transaction.atomic
def confirm_email(*, user: User, code: str) -> User:
    raw = (code or "").strip()
    candidates = {raw}
    if raw.isdigit():
        candidates.add(raw.zfill(6))
    entry = (
        EmailConfirmationCode.objects.filter(user=user, code__in=candidates, is_used=False)
        .order_by("-created_at")
        .first()
    )
    if entry is None or not entry.is_valid:
        raise ValueError("Неверный или просроченный код подтверждения")
    entry.is_used = True
    entry.save(update_fields=["is_used"])
    user.is_email_confirmed = True
    user.save(update_fields=["is_email_confirmed"])
    return user


@transaction.atomic
def submit_verification(
    *,
    user: User,
    full_name: str,
    passport_series: str,
    passport_number: str,
    birth_date: str,
    issued_by: str,
    issue_date: str,
    department_code: str = "",
) -> VerificationRequest:
    if not user.is_email_confirmed:
        raise ValueError("Сначала подтвердите email")
    if user.is_identity_verified:
        raise ValueError("Пользователь уже верифицирован")

    personal, _ = PersonalData.objects.update_or_create(
        user=user,
        defaults={
            "full_name": full_name,
            "passport_series": passport_series,
            "passport_number": passport_number,
            "birth_date": birth_date,
            "issued_by": issued_by,
            "issue_date": issue_date,
            "department_code": department_code,
        },
    )
    pending = VerificationRequest.objects.filter(
        user=user, status=VerificationRequest.Status.PENDING
    ).exists()
    if pending:
        raise ValueError("Заявка на верификацию уже на проверке")

    return VerificationRequest.objects.create(
        user=user,
        personal_data=personal,
        status=VerificationRequest.Status.PENDING,
    )


@transaction.atomic
def review_verification(
    *,
    request_obj: VerificationRequest,
    reviewer: User,
    approve: bool,
    comment: str = "",
) -> VerificationRequest:
    if not reviewer.has_capability("can_review_verification"):
        raise PermissionError("Недостаточно прав для проверки верификации")
    if request_obj.status != VerificationRequest.Status.PENDING:
        raise ValueError("Заявка уже обработана")

    request_obj.reviewer = reviewer
    request_obj.review_comment = comment
    request_obj.reviewed_at = timezone.now()
    user = request_obj.user
    if approve:
        request_obj.status = VerificationRequest.Status.APPROVED
        user.is_identity_verified = True
        user.save(update_fields=["is_identity_verified"])
        request_obj.save()
    else:
        request_obj.status = VerificationRequest.Status.REJECTED
        if user.is_identity_verified:
            user.is_identity_verified = False
            user.save(update_fields=["is_identity_verified"])
        personal = request_obj.personal_data
        request_obj.personal_data = None
        request_obj.save()
        if personal is not None:
            PersonalData.objects.filter(pk=personal.pk).delete()
    return request_obj


@transaction.atomic
def update_profile(
    *,
    user: User,
    nickname: str | None = None,
    bio: str | None = None,
    avatar=None,
    background=None,
    clear_avatar: bool = False,
    clear_background: bool = False,
) -> Profile:
    profile, _ = Profile.objects.get_or_create(user=user)
    if nickname is not None:
        user.nickname = nickname.strip()
        user.save(update_fields=["nickname"])
    if bio is not None:
        profile.bio = bio
    if clear_avatar:
        if profile.avatar:
            profile.avatar.delete(save=False)
        profile.avatar = None
    elif avatar is not None:
        profile.avatar = avatar
    if clear_background:
        if profile.background:
            profile.background.delete(save=False)
        profile.background = None
    elif background is not None:
        profile.background = background
    profile.save()
    return profile


def actor_can_moderate_users(actor: User) -> bool:
    if not actor or not actor.is_authenticated:
        return False
    if actor.is_blocked:
        return False
    return bool(
        actor.is_superuser
        or actor.has_capability("can_moderate_content")
        or actor.has_capability("can_manage_roles")
    )


def actor_is_full_admin(actor: User) -> bool:
    return bool(actor.is_superuser or actor.has_capability("can_manage_roles"))


def can_block_user(*, actor: User, target: User) -> bool:
    if not actor_can_moderate_users(actor):
        return False
    if not target or not target.pk:
        return False
    if actor.pk == target.pk:
        return False
    if target.is_superuser and not actor.is_superuser:
        return False
    if not actor_is_full_admin(actor) and target.is_moderation_protected():
        return False
    return True


def can_unblock_user(*, actor: User, target: User) -> bool:
    return can_block_user(actor=actor, target=target)


def block_user(*, actor: User, target: User, reason: str) -> User:
    if not can_block_user(actor=actor, target=target):
        raise PermissionError("Недостаточно прав для блокировки этого пользователя")
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ValueError("Укажите причину блокировки")
    if len(cleaned) > 1000:
        raise ValueError("Причина слишком длинная")
    target.is_blocked = True
    target.block_reason = cleaned
    target.blocked_at = timezone.now()
    target.blocked_by = actor
    target.save(update_fields=["is_blocked", "block_reason", "blocked_at", "blocked_by"])
    return target

def unblock_user(*, actor: User, target: User) -> User:
    if not can_unblock_user(actor=actor, target=target):
        raise PermissionError("Недостаточно прав для разблокировки этого пользователя")
    target.is_blocked = False
    target.block_reason = ""
    target.blocked_at = None
    target.blocked_by = None
    target.save(update_fields=["is_blocked", "block_reason", "blocked_at", "blocked_by"])
    return target
