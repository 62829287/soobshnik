from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import User
from accounts.views import require_verified
from config.sql_security import sanitize_search_query

from .forms import CommunityForm
from .models import Community, CommunityMembership
from . import services


@require_verified
def community_list(request):
    q = sanitize_search_query(request.GET.get("q", ""))
    tag = sanitize_search_query(request.GET.get("tag", ""), max_length=64)
    data = services.discover_communities(user=request.user, q=q, tag=tag)
    return render(
        request,
        "communities/list.html",
        {
            "q": q,
            "tag": tag,
            "my_communities": data["my_communities"],
            "search_results": data["search_results"],
            "recommendations": data["recommendations"],
            "all_tags": data["all_tags"],
        },
    )


@require_verified
def community_detail(request, slug):
    community = get_object_or_404(Community.objects.select_related("owner"), slug=slug)
    membership = community.memberships.filter(user=request.user).select_related("user").first()
    is_member = community.user_is_member(request.user)
    can_post = community.user_can_post(request.user)
    can_manage = services.user_can_manage_members(actor=request.user, community=community)

    has_more = False
    next_before = ""
    if not community.is_public and not is_member and not request.user.is_superuser:
        messages.warning(request, "Сообщество закрытое. Вступите, чтобы видеть ленту.")
        posts = []
    else:
        from posts import archive as archive_ops
        from posts import services as post_services

        before = (request.GET.get("before") or "").strip() or None
        posts = post_services.annotate_can_delete(
            request.user,
            archive_ops.community_posts_merged(community, limit=50, before=before),
        )
        if posts:
            has_more = archive_ops.has_older_community(community, posts[-1].created_at)
            next_before = posts[-1].created_at.isoformat() if has_more else ""

    from posts.models import ArchivedLike, Like, Post

    liked_ids: set[int] = set()
    if posts:
        hot_ids = [p.id for p in posts if isinstance(p, Post)]
        cold_ids = [p.id for p in posts if not isinstance(p, Post)]
        if hot_ids:
            liked_ids.update(
                Like.objects.filter(user=request.user, post_id__in=hot_ids).values_list(
                    "post_id", flat=True
                )
            )
        if cold_ids:
            liked_ids.update(
                ArchivedLike.objects.filter(
                    user=request.user, post_id__in=cold_ids
                ).values_list("post_id", flat=True)
            )

    members_count = max(community.memberships.count(), 1)

    return render(
        request,
        "communities/detail.html",
        {
            "community": community,
            "is_member": is_member,
            "can_post": can_post,
            "can_manage": can_manage,
            "membership": membership,
            "members_count": members_count,
            "posts": posts,
            "liked_ids": liked_ids,
            "tags": community.tag_list(),
            "has_more": has_more,
            "next_before": next_before,
        },
    )


@require_verified
def community_members(request, slug):
    community = get_object_or_404(Community.objects.select_related("owner"), slug=slug)
    is_member = community.user_is_member(request.user)
    can_manage = services.user_can_manage_members(actor=request.user, community=community)

    if not community.is_public and not is_member and not request.user.is_superuser:
        messages.error(request, "Нет доступа к списку участников.")
        return redirect("communities:detail", slug=slug)

    q = sanitize_search_query(request.GET.get("q"))
    memberships = community.memberships.select_related("user", "user__profile")

    if q:
        filters = Q(user__username__icontains=q) | Q(user__nickname__icontains=q)
        if q.isdigit():
            filters |= Q(user_id=int(q))
        memberships = memberships.filter(filters)

    results = list(memberships.order_by("user__username")[:100])
    owner_id = community.owner_id
    owner_membership = next((m for m in results if m.user_id == owner_id), None)
    others = [m for m in results if m.user_id != owner_id]
    ordered = ([owner_membership] + others) if owner_membership else others

    return render(
        request,
        "communities/members.html",
        {
            "community": community,
            "q": q,
            "results": ordered,
            "owner_id": owner_id,
            "can_manage": can_manage,
            "searched": bool(q),
        },
    )


@require_verified
@require_http_methods(["GET", "POST"])
def community_create(request):
    form = CommunityForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            community = services.create_community(
                owner=request.user,
                name=form.cleaned_data["name"],
                description=form.cleaned_data.get("description") or "",
                is_public=form.cleaned_data.get("is_public", True),
                cover=form.cleaned_data.get("cover"),
                tags=form.cleaned_data.get("tags") or "",
            )
            messages.success(request, "Сообщество создано.")
            return redirect("communities:detail", slug=community.slug)
        except PermissionError as exc:
            messages.error(request, str(exc))
    return render(request, "communities/create.html", {"form": form})


@require_verified
@require_POST
def community_join(request, slug):
    community = get_object_or_404(Community, slug=slug)
    try:
        services.join_community(user=request.user, community=community)
        messages.success(request, "Вы вступили в сообщество.")
    except PermissionError as exc:
        messages.error(request, str(exc))
    return redirect("communities:detail", slug=slug)


@require_verified
@require_POST
def community_leave(request, slug):
    community = get_object_or_404(Community, slug=slug)
    try:
        services.leave_community(user=request.user, community=community)
        messages.success(request, "Вы покинули сообщество.")
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("communities:detail", slug=slug)


@require_verified
@require_POST
def member_set_can_post(request, slug, user_id):
    community = get_object_or_404(Community, slug=slug)
    member_user = get_object_or_404(User, pk=user_id)
    can_post = request.POST.get("can_post") == "1"
    try:
        services.set_member_can_post(
            actor=request.user,
            community=community,
            member_user=member_user,
            can_post=can_post,
        )
        messages.success(
            request,
            f"@{member_user.username}: посты {'разрешены' if can_post else 'запрещены'}.",
        )
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    next_q = sanitize_search_query(request.POST.get("q"))
    members_url = reverse("communities:members", kwargs={"slug": slug})
    if next_q:
        return redirect(f"{members_url}?{urlencode({'q': next_q})}")
    return redirect(members_url)
