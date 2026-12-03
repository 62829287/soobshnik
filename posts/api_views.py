from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from accounts.permissions import CanModerateContent, IsAppUser, IsVerifiedOrReadOnly

from .models import Comment, Post
from .serializers import (
    CommentCreateSerializer,
    CommentSerializer,
    PostCreateSerializer,
    PostSerializer,
)
from . import archive as archive_ops
from . import services


class PostViewSet(viewsets.ModelViewSet):
    queryset = (
        Post.objects.select_related("author", "community")
        .prefetch_related("attachments", "likes", "comments")
        .filter(is_published=True, is_hidden=False)
    )
    permission_classes = [IsVerifiedOrReadOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filterset_fields = ("community", "post_type", "author")
    search_fields = ("title", "body")
    ordering_fields = ("created_at", "updated_at")

    def get_serializer_class(self):
        if self.action == "create":
            return PostCreateSerializer
        return PostSerializer

    def get_permissions(self):
        if self.action in {"create", "like", "comment", "update", "partial_update", "destroy"}:
            return [IsAppUser()]
        if self.action == "hide":
            return [CanModerateContent()]
        return super().get_permissions()

    def get_queryset(self):
        user = self.request.user
        if user.is_authenticated:
            return services.feed_queryset_for(user)
        return Post.objects.filter(
            is_published=True,
            is_hidden=False,
            community__isnull=True,
        )

    def get_object(self):
        lookup = self.kwargs.get(self.lookup_field)
        try:
            pk = int(lookup)
        except (TypeError, ValueError):
            return super().get_object()
        post = archive_ops.get_post_by_id(pk)
        if post is None:
            from rest_framework.exceptions import NotFound

            raise NotFound()
        self.check_object_permissions(self.request, post)
        return post

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        files = request.FILES.getlist("files") or request.FILES.getlist("files[]")
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        validated["files"] = files or validated.get("files") or []
        try:
            post = services.create_post(author=request.user, **validated)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            PostSerializer(post, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def perform_update(self, serializer):
        post = self.get_object()
        if archive_ops.is_archived_post(post):
            from rest_framework.exceptions import ValidationError

            raise ValidationError(
                {"detail": "Архивный пост нельзя редактировать через API. Верните его в основную таблицу."}
            )
        if post.author_id != self.request.user.id and not self.request.user.has_capability(
            "can_moderate_content"
        ):
            raise PermissionError("Недостаточно прав")
        serializer.save()

    def perform_destroy(self, instance):
        services.delete_post(user=self.request.user, post=instance)

    @action(detail=True, methods=["post"])
    def like(self, request, pk=None):
        post = self.get_object()
        try:
            liked, count = services.toggle_like(user=request.user, post=post)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response({"liked": liked, "likes_count": count})

    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        post = self.get_object()
        if request.method == "GET":
            qs = post.comments.filter(is_hidden=False).select_related("author")
            page = self.paginate_queryset(qs)
            serializer = CommentSerializer(page or qs, many=True)
            if page is not None:
                return self.get_paginated_response(serializer.data)
            return Response(serializer.data)

        serializer = CommentCreateSerializer(
            data=request.data,
            context={"request": request, "post": post},
        )
        serializer.is_valid(raise_exception=True)
        try:
            comment = serializer.save()
        except (PermissionError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def hide(self, request, pk=None):
        post = self.get_object()
        post.is_hidden = True
        post.save(update_fields=["is_hidden"])
        return Response(PostSerializer(post, context={"request": request}).data)


class CommentViewSet(viewsets.ModelViewSet):
    queryset = Comment.objects.select_related("author", "post")
    serializer_class = CommentSerializer
    permission_classes = [IsAppUser]

    def get_queryset(self):
        qs = super().get_queryset()
        if not self.request.user.has_capability("can_moderate_content"):
            qs = qs.filter(is_hidden=False)
        return qs

    def perform_destroy(self, instance):
        services.delete_comment(user=self.request.user, comment=instance)

    @action(detail=True, methods=["post"], permission_classes=[CanModerateContent])
    def hide(self, request, pk=None):
        comment = self.get_object()
        services.delete_comment(user=request.user, comment=comment)
        return Response(CommentSerializer(comment).data)
