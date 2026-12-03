from django.urls import include, path
from rest_framework.routers import DefaultRouter

from accounts.api_views import (
    ConfirmEmailAPIView,
    MeAPIView,
    PersonalDataAPIView,
    ProfileUpdateAPIView,
    RegisterAPIView,
    ResendEmailCodeAPIView,
    UserPublicViewSet,
    VerificationRequestViewSet,
    VerificationReviewAPIView,
    VerificationSubmitAPIView,
)
from accounts.jwt_views import (
    CookieTokenLogoutView,
    CookieTokenObtainPairView,
    CookieTokenRefreshView,
    SessionTokensAPIView,
)
from communities.api_views import CommunityViewSet
from platform_admin.api_views import DatabaseBackupViewSet
from posts.api_views import CommentViewSet, PostViewSet

router = DefaultRouter()
router.register(r"users", UserPublicViewSet, basename="api-users")
router.register(r"communities", CommunityViewSet, basename="api-communities")
router.register(r"posts", PostViewSet, basename="api-posts")
router.register(r"comments", CommentViewSet, basename="api-comments")
router.register(r"verifications", VerificationRequestViewSet, basename="api-verifications")
router.register(r"backups", DatabaseBackupViewSet, basename="api-backups")

urlpatterns = [
    path("auth/register/", RegisterAPIView.as_view(), name="api-register"),
    path("auth/token/", CookieTokenObtainPairView.as_view(), name="api-token"),
    path("auth/token/refresh/", CookieTokenRefreshView.as_view(), name="api-token-refresh"),
    path("auth/token/logout/", CookieTokenLogoutView.as_view(), name="api-token-logout"),
    path("auth/token/session/", SessionTokensAPIView.as_view(), name="api-token-session"),
    path("auth/me/", MeAPIView.as_view(), name="api-me"),
    path("auth/confirm-email/", ConfirmEmailAPIView.as_view(), name="api-confirm-email"),
    path("auth/resend-email-code/", ResendEmailCodeAPIView.as_view(), name="api-resend-email"),
    path("auth/profile/", ProfileUpdateAPIView.as_view(), name="api-profile"),
    path("auth/personal-data/", PersonalDataAPIView.as_view(), name="api-personal-data"),
    path("auth/verification/", VerificationSubmitAPIView.as_view(), name="api-verification-submit"),
    path(
        "auth/verification/<int:pk>/review/",
        VerificationReviewAPIView.as_view(),
        name="api-verification-review",
    ),
    path("", include(router.urls)),
]
