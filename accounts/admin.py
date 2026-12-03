from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import (
    EmailConfirmationCode,
    PersonalData,
    Profile,
    Role,
    User,
    VerificationRequest,
)


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "can_moderate_content",
        "can_review_verification",
        "can_manage_backups",
        "can_manage_roles",
    )
    search_fields = ("code", "name")

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        from django.conf import settings

        if obj and obj.code == settings.ROLE_SUPERADMIN:
            for name in (
                "code",
                "can_moderate_content",
                "can_review_verification",
                "can_manage_backups",
                "can_manage_roles",
            ):
                if name not in readonly:
                    readonly.append(name)
        return readonly

    def save_model(self, request, obj, form, change):
        from django.conf import settings

        if obj.code == settings.ROLE_SUPERADMIN:
            obj.can_moderate_content = True
            obj.can_review_verification = True
            obj.can_manage_backups = True
            obj.can_manage_roles = True
        super().save_model(request, obj, form, change)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = (
        "email",
        "username",
        "nickname",
        "role",
        "is_email_confirmed",
        "is_identity_verified",
        "is_staff",
    )
    list_filter = ("role", "is_email_confirmed", "is_identity_verified", "is_staff")
    search_fields = ("email", "username", "nickname")
    ordering = ("email",)
    fieldsets = DjangoUserAdmin.fieldsets + (
        (
            "Сообщник+",
            {
                "fields": (
                    "nickname",
                    "role",
                    "is_email_confirmed",
                    "is_identity_verified",
                )
            },
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "username", "password1", "password2", "role"),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj and request.user.pk == obj.pk and request.user.is_superuser:
            for name in (
                "is_active",
                "is_staff",
                "is_superuser",
                "role",
                "is_email_confirmed",
                "is_identity_verified",
                "groups",
                "user_permissions",
            ):
                if name not in readonly:
                    readonly.append(name)
        return readonly

    def save_model(self, request, obj, form, change):
        if change and request.user.pk == obj.pk and request.user.is_superuser:
            obj.is_active = True
            obj.is_staff = True
            obj.is_superuser = True
            obj.is_email_confirmed = True
            obj.is_identity_verified = True
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and request.user.pk == obj.pk:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at")
    search_fields = ("user__email", "user__username")


@admin.register(PersonalData)
class PersonalDataAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at")
    search_fields = ("user__email", "user__username")
    readonly_fields = ("created_at", "updated_at")


@admin.register(EmailConfirmationCode)
class EmailConfirmationCodeAdmin(admin.ModelAdmin):
    list_display = ("user", "code", "created_at", "expires_at", "is_used")
    list_filter = ("is_used",)


@admin.register(VerificationRequest)
class VerificationRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "reviewer", "created_at", "reviewed_at")
    list_filter = ("status",)
    search_fields = ("user__email", "user__username")
