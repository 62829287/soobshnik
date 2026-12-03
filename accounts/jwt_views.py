from django.conf import settings
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .models import User
from .presence import clear_presence, touch_presence
from .serializers import UserSerializer
from .tokens import clear_jwt_cookies, issue_token_pair, set_jwt_cookies


class EmailTokenObtainPairSerializer(TokenObtainPairSerializer):
    username_field = User.EMAIL_FIELD


class CookieTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code != 200:
            return response
        access = response.data.get("access")
        refresh = response.data.get("refresh")
        if access:
            response.set_cookie(
                settings.JWT_ACCESS_COOKIE,
                access,
                max_age=int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()),
                httponly=True,
                secure=settings.JWT_COOKIE_SECURE,
                samesite=settings.JWT_COOKIE_SAMESITE,
                path="/",
            )
        if refresh:
            response.set_cookie(
                settings.JWT_REFRESH_COOKIE,
                refresh,
                max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
                httponly=True,
                secure=settings.JWT_COOKIE_SECURE,
                samesite=settings.JWT_COOKIE_SAMESITE,
                path="/",
            )
        user = User.objects.filter(email__iexact=request.data.get("email", "")).first()
        if user:
            touch_presence(user, force=True)
            response.data["user"] = UserSerializer(user, context={"request": request}).data
        return response


class CookieTokenRefreshView(TokenRefreshView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        if not data.get("refresh"):
            cookie_refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE)
            if cookie_refresh:
                data["refresh"] = cookie_refresh
        serializer = self.get_serializer(data=data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0]) from exc

        access = serializer.validated_data["access"]
        refresh = serializer.validated_data.get("refresh")
        body = {"access": access}
        if refresh:
            body["refresh"] = refresh
        response = Response(body, status=status.HTTP_200_OK)
        response.set_cookie(
            settings.JWT_ACCESS_COOKIE,
            access,
            max_age=int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()),
            httponly=True,
            secure=settings.JWT_COOKIE_SECURE,
            samesite=settings.JWT_COOKIE_SAMESITE,
            path="/",
        )
        if refresh:
            response.set_cookie(
                settings.JWT_REFRESH_COOKIE,
                refresh,
                max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
                httponly=True,
                secure=settings.JWT_COOKIE_SECURE,
                samesite=settings.JWT_COOKIE_SAMESITE,
                path="/",
            )
        return response


class CookieTokenLogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        clear_presence(request.user)
        response = Response({"detail": "Вы вышли"}, status=status.HTTP_200_OK)
        clear_jwt_cookies(response)
        return response


class SessionTokensAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        tokens = issue_token_pair(request.user)
        response = Response(tokens)
        set_jwt_cookies(response, request.user)
        touch_presence(request.user, force=True)
        return response
