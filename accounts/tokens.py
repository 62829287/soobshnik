from __future__ import annotations

from django.conf import settings
from django.http import HttpResponse
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User


def issue_token_pair(user: User) -> dict[str, str]:
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }


def set_jwt_cookies(response: HttpResponse, user: User) -> dict[str, str]:
    tokens = issue_token_pair(user)
    access_max_age = int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())
    refresh_max_age = int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
    secure = settings.JWT_COOKIE_SECURE
    samesite = settings.JWT_COOKIE_SAMESITE
    response.set_cookie(
        settings.JWT_ACCESS_COOKIE,
        tokens["access"],
        max_age=access_max_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    response.set_cookie(
        settings.JWT_REFRESH_COOKIE,
        tokens["refresh"],
        max_age=refresh_max_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    return tokens


def clear_jwt_cookies(response: HttpResponse) -> None:
    response.delete_cookie(settings.JWT_ACCESS_COOKIE, path="/")
    response.delete_cookie(settings.JWT_REFRESH_COOKIE, path="/")
