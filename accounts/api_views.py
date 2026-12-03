from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PersonalData, User, VerificationRequest
from .permissions import CanReviewVerification, IsAppUser
from .serializers import (
    ConfirmEmailSerializer,
    PersonalDataSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    UserSerializer,
    VerificationRequestSerializer,
    VerificationReviewSerializer,
    VerificationSubmitSerializer,
)


class RegisterAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        from .presence import touch_presence
        from .tokens import issue_token_pair, set_jwt_cookies

        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        tokens = issue_token_pair(user)
        touch_presence(user, force=True)
        payload = UserSerializer(user, context={"request": request}).data
        payload["access"] = tokens["access"]
        payload["refresh"] = tokens["refresh"]
        response = Response(payload, status=status.HTTP_201_CREATED)
        set_jwt_cookies(response, user)
        return response


class MeAPIView(generics.RetrieveAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ConfirmEmailAPIView(APIView):
    def post(self, request):
        serializer = ConfirmEmailSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            user = serializer.save()
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(UserSerializer(user, context={"request": request}).data)


class ResendEmailCodeAPIView(APIView):
    def post(self, request):
        from .models import EmailConfirmationCode
        from .services import send_confirmation_email

        if request.user.is_email_confirmed:
            return Response({"detail": "Email уже подтверждён"}, status=status.HTTP_400_BAD_REQUEST)
        code = EmailConfirmationCode.issue_for(request.user)
        if send_confirmation_email(request.user, code):
            return Response({"detail": "Код отправлен на почту"})
        payload = {"detail": "Не удалось отправить письмо: SMTP недоступен"}
        from django.conf import settings

        if settings.DEBUG:
            payload["debug_code"] = code.code
        return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class ProfileUpdateAPIView(APIView):
    permission_classes = [IsAppUser]

    def patch(self, request):
        serializer = ProfileUpdateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        profile = serializer.save()
        return Response(
            UserSerializer(profile.user, context={"request": request}).data
        )


class VerificationSubmitAPIView(APIView):
    def post(self, request):
        serializer = VerificationSubmitSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            obj = serializer.save()
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            VerificationRequestSerializer(obj, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class VerificationRequestViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = VerificationRequestSerializer
    permission_classes = [CanReviewVerification]

    def get_queryset(self):
        return VerificationRequest.objects.select_related("user").all()


class VerificationReviewAPIView(APIView):
    permission_classes = [CanReviewVerification]

    def post(self, request, pk):
        obj = get_object_or_404(VerificationRequest, pk=pk)
        serializer = VerificationReviewSerializer(
            data=request.data,
            context={"request": request, "verification": obj},
        )
        serializer.is_valid(raise_exception=True)
        try:
            updated = serializer.save()
        except (ValueError, PermissionError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(VerificationRequestSerializer(updated, context={"request": request}).data)


class PersonalDataAPIView(APIView):
    def get(self, request):
        data = get_object_or_404(PersonalData, user=request.user)
        return Response(PersonalDataSerializer(data).data)


class UserPublicViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = User.objects.select_related("role", "profile").filter(is_active=True)
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = "username"
    search_fields = ("username", "nickname", "email")
