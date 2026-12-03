from rest_framework import serializers

from accounts.models import User

from .models import Community, CommunityMembership
from . import services


class CommunitySerializer(serializers.ModelSerializer):
    owner_id = serializers.IntegerField(source="owner.id", read_only=True)
    members_count = serializers.IntegerField(source="memberships.count", read_only=True)
    tags_list = serializers.SerializerMethodField()
    can_post = serializers.SerializerMethodField()
    is_member = serializers.SerializerMethodField()

    class Meta:
        model = Community
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "tags",
            "tags_list",
            "cover",
            "owner_id",
            "is_public",
            "members_count",
            "can_post",
            "is_member",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("slug", "created_at", "updated_at")

    def get_tags_list(self, obj):
        return obj.tag_list()

    def get_can_post(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return obj.user_can_post(request.user)

    def get_is_member(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return obj.user_is_member(request.user)


class CommunityCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(required=False, allow_blank=True)
    tags = serializers.CharField(required=False, allow_blank=True)
    is_public = serializers.BooleanField(default=True)
    cover = serializers.ImageField(required=False, allow_null=True)

    def create(self, validated_data):
        return services.create_community(owner=self.context["request"].user, **validated_data)


class CommunityMembershipSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    effective_can_post = serializers.BooleanField(read_only=True)

    class Meta:
        model = CommunityMembership
        fields = (
            "id",
            "community",
            "user",
            "username",
            "role",
            "can_post",
            "effective_can_post",
            "joined_at",
        )
        read_only_fields = ("joined_at", "effective_can_post")


class MemberCanPostSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    can_post = serializers.BooleanField()

    def save(self, **kwargs):
        community = self.context["community"]
        actor = self.context["request"].user
        member_user = User.objects.get(pk=self.validated_data["user_id"])
        return services.set_member_can_post(
            actor=actor,
            community=community,
            member_user=member_user,
            can_post=self.validated_data["can_post"],
        )
