from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.UserLoginView.as_view(), name="login"),
    path("logout/", views.UserLogoutView.as_view(), name="logout"),
    path("presence/", views.presence_ping, name="presence"),
    path("confirm-email/", views.confirm_email, name="confirm_email"),
    path("resend-email-code/", views.resend_email_code, name="resend_email_code"),
    path("verification/", views.verification, name="verification"),
    path("verification/queue/", views.verification_queue, name="verification_queue"),
    path("verification/<int:pk>/review/", views.verification_review, name="verification_review"),
    path("profile/", views.profile_detail, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("u/<str:username>/", views.profile_detail, name="user_profile"),
]
