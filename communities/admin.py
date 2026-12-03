from django.contrib import admin

from .models import Community, CommunityMembership


class MembershipInline(admin.TabularInline):
    model = CommunityMembership
    extra = 0


@admin.register(Community)
class CommunityAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "owner", "tags", "is_public", "created_at")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "slug", "tags", "description")
    inlines = [MembershipInline]


@admin.register(CommunityMembership)
class CommunityMembershipAdmin(admin.ModelAdmin):
    list_display = ("community", "user", "role", "can_post", "joined_at")
    list_filter = ("role", "can_post")
