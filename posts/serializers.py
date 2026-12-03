from rest_framework import serializers

from communities.models import Community

from .models import ArchivedLike, Attachment, Comment, Like, Post
from . import archive as archive_ops
from . import services


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attachment
        fields = ("id", "file", "attachment_type", "original_name", "uploaded_at")
        read_only_fields = ("attachment_type", "original_name", "uploaded_at")


class CommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", read_only=True)

    class Meta:
        model = Comment
        fields = (
            "id",
            "post",
            "author",
            "author_name",
            "parent",
            "body",
            "is_hidden",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("author", "is_hidden", "created_at", "updated_at")


class PostSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", read_only=True)
    attachments = AttachmentSerializer(many=True, read_only=True)
    likes_count = serializers.IntegerField(read_only=True)
    comments_count = serializers.IntegerField(read_only=True)
    liked_by_me = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = (
            "id",
            "author",
            "author_name",
            "community",
            "title",
            "body",
            "post_type",
            "media_layout",
            "is_published",
            "is_hidden",
            "attachments",
            "likes_count",
            "comments_count",
            "liked_by_me",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("author", "is_hidden", "created_at", "updated_at")

    def get_liked_by_me(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        if archive_ops.is_archived_post(obj):
            return ArchivedLike.objects.filter(post=obj, user=request.user).exists()
        return Like.objects.filter(post=obj, user=request.user).exists()


class PostCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    body = serializers.CharField(required=False, allow_blank=True)
    post_type = serializers.ChoiceField(choices=Post.PostType.choices, default=Post.PostType.TEXT)
    media_layout = serializers.ChoiceField(
        choices=Post.MediaLayout.choices,
        required=False,
        default=Post.MediaLayout.COLLAGE,
    )
    community = serializers.PrimaryKeyRelatedField(
        queryset=Community.objects.all(), required=False, allow_null=True
    )
    files = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        allow_empty=True,
    )

    def validate(self, attrs):
        if not attrs.get("body") and not attrs.get("files"):
            raise serializers.ValidationError("Нужен текст или вложения")
        return attrs

    def create(self, validated_data):
        files = validated_data.pop("files", [])
        return services.create_post(
            author=self.context["request"].user,
            files=files,
            **validated_data,
        )


class CommentCreateSerializer(serializers.Serializer):
    body = serializers.CharField()
    parent = serializers.PrimaryKeyRelatedField(
        queryset=Comment.objects.all(), required=False, allow_null=True
    )

    def create(self, validated_data):
        post = self.context["post"]
        return services.add_comment(
            author=self.context["request"].user,
            post=post,
            body=validated_data["body"],
            parent=validated_data.get("parent"),
        )
