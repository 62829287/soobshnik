
from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from django.utils.text import slugify

from accounts.models import User

from .models import Community, CommunityMembership


def normalize_tags(tags: str | list[str] | None) -> str:
    if tags is None:
        return ""
    if isinstance(tags, list):
        parts = tags
    else:
        parts = tags.replace(";", ",").replace("#", " ").replace(",", " ").split()
    cleaned = []
    for part in parts:
        tag = slugify(part, allow_unicode=True).replace("-", "") or part.strip().lower()
        tag = tag.strip().lower()
        if tag and tag not in cleaned:
            cleaned.append(tag)
    return ", ".join(cleaned[:12])


@transaction.atomic
def create_community(
    *,
    owner: User,
    name: str,
    description: str = "",
    is_public: bool = True,
    cover=None,
    tags: str = "",
) -> Community:
    if not owner.can_use_app and not owner.is_superuser:
        raise PermissionError("Только верифицированные пользователи могут создавать сообщества")
    community = Community.objects.create(
        owner=owner,
        name=name.strip(),
        description=description,
        is_public=is_public,
        cover=cover,
        tags=normalize_tags(tags),
    )
    CommunityMembership.objects.get_or_create(
        community=community,
        user=owner,
        defaults={
            "role": CommunityMembership.MembershipRole.ADMIN,
            "can_post": True,
        },
    )
    return community


@transaction.atomic
def join_community(*, user: User, community: Community) -> CommunityMembership:
    if not user.can_use_app and not user.is_superuser:
        raise PermissionError("Нужна верификация")
    membership, created = CommunityMembership.objects.get_or_create(
        community=community,
        user=user,
        defaults={
            "role": CommunityMembership.MembershipRole.MEMBER,
            "can_post": False,
        },
    )
    return membership


def leave_community(*, user: User, community: Community) -> None:
    if community.owner_id == user.id:
        raise ValueError("Владелец не может покинуть сообщество")
    CommunityMembership.objects.filter(community=community, user=user).delete()


def user_can_manage_members(*, actor: User, community: Community) -> bool:
    if actor.is_superuser:
        return True
    if community.owner_id == actor.id:
        return True
    return community.memberships.filter(
        user=actor,
        role__in=[
            CommunityMembership.MembershipRole.ADMIN,
        ],
    ).exists()


@transaction.atomic
def set_member_can_post(
    *,
    actor: User,
    community: Community,
    member_user: User,
    can_post: bool,
) -> CommunityMembership:
    if not user_can_manage_members(actor=actor, community=community):
        raise PermissionError("Только владелец/админ может назначать авторов")
    if member_user.id == community.owner_id:
        raise ValueError("Владелец всегда может публиковать посты")
    membership = CommunityMembership.objects.filter(community=community, user=member_user).first()
    if membership is None:
        raise ValueError("Пользователь не состоит в сообществе")
    if membership.role in {
        CommunityMembership.MembershipRole.ADMIN,
        CommunityMembership.MembershipRole.MODERATOR,
    }:

        membership.can_post = True
        membership.save(update_fields=["can_post"])
        return membership
    membership.can_post = bool(can_post)
    membership.save(update_fields=["can_post"])
    return membership


def communities_for_posting(user: User):
    if not user.is_authenticated:
        return Community.objects.none()
    if user.is_superuser:
        return Community.objects.all().order_by("name")
    member_ids = CommunityMembership.objects.filter(user=user).filter(
        Q(can_post=True)
        | Q(role__in=[
            CommunityMembership.MembershipRole.ADMIN,
            CommunityMembership.MembershipRole.MODERATOR,
        ])
        | Q(community__owner=user)
    ).values_list("community_id", flat=True)
    owned = Community.objects.filter(owner=user).values_list("id", flat=True)
    return Community.objects.filter(Q(id__in=member_ids) | Q(id__in=owned)).distinct().order_by("name")


def discover_communities(*, user: User, q: str = "", tag: str = ""):
    qs = Community.objects.select_related("owner").all()
    q = (q or "").strip()
    tag = (tag or "").strip().lower()
    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(description__icontains=q)
            | Q(tags__icontains=q)
        )
    if tag:
        qs = qs.filter(tags__icontains=tag)

    joined_ids = set(
        CommunityMembership.objects.filter(user=user).values_list("community_id", flat=True)
    )
    joined_ids.update(Community.objects.filter(owner=user).values_list("id", flat=True))

    my_communities = list(qs.filter(id__in=joined_ids).order_by("name"))
    others = qs.exclude(id__in=joined_ids)

    recommendations = []
    if not q and not tag:
        recommendations = list(
            Community.objects.filter(is_public=True)
            .exclude(id__in=joined_ids)
            .select_related("owner")
            .order_by("?")[:6]
        )
        recommended_ids = {c.id for c in recommendations}
        search_results = list(
            others.exclude(id__in=recommended_ids).order_by("-created_at")[:30]
        )
    else:
        search_results = list(others.order_by("name")[:50])

    return {
        "my_communities": my_communities,
        "search_results": search_results,
        "recommendations": recommendations,
        "all_tags": _collect_tags(),
    }


def _collect_tags() -> list[str]:
    tags: set[str] = set()
    for raw in Community.objects.exclude(tags="").values_list("tags", flat=True):
        for part in Community(tags=raw).tag_list():
            tags.add(part)
    return sorted(tags)
