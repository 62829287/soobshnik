from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsAppUser, IsVerifiedOrReadOnly

from .models import Community, CommunityMembership
from .serializers import (
    CommunityCreateSerializer,
    CommunityMembershipSerializer,
    CommunitySerializer,
    MemberCanPostSerializer,
)
from . import services


class CommunityViewSet(viewsets.ModelViewSet):
    queryset = Community.objects.select_related("owner").prefetch_related("memberships")
    lookup_field = "slug"
    permission_classes = [IsVerifiedOrReadOnly]
    search_fields = ("name", "description", "tags")
    filterset_fields = ("is_public",)

    def get_serializer_class(self):
        if self.action == "create":
            return CommunityCreateSerializer
        return CommunitySerializer

    def get_permissions(self):
        if self.action in {
            "create",
            "join",
            "leave",
            "update",
            "partial_update",
            "destroy",
            "set_can_post",
        }:
            return [IsAppUser()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            community = serializer.save()
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            CommunitySerializer(community, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def perform_update(self, serializer):
        community = self.get_object()
        user = self.request.user
        if community.owner_id != user.id and not user.is_superuser:
            raise PermissionError("Недостаточно прав")
        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user
        if instance.owner_id != user.id and not user.is_superuser:
            raise PermissionError("Недостаточно прав")
        instance.delete()

    @action(detail=True, methods=["post"])
    def join(self, request, slug=None):
        community = self.get_object()
        try:
            membership = services.join_community(user=request.user, community=community)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(CommunityMembershipSerializer(membership).data)

    @action(detail=True, methods=["post"])
    def leave(self, request, slug=None):
        community = self.get_object()
        try:
            services.leave_community(user=request.user, community=community)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"])
    def members(self, request, slug=None):
        community = self.get_object()
        qs = CommunityMembership.objects.filter(community=community).select_related("user")
        page = self.paginate_queryset(qs)
        serializer = CommunityMembershipSerializer(page or qs, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="set-can-post")
    def set_can_post(self, request, slug=None):
        community = self.get_object()
        serializer = MemberCanPostSerializer(
            data=request.data,
            context={"request": request, "community": community},
        )
        serializer.is_valid(raise_exception=True)
        try:
            membership = serializer.save()
        except (PermissionError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CommunityMembershipSerializer(membership).data)
