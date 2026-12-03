def user_flags(request):
    user = getattr(request, "user", None)
    sidebar_communities = []
    pending_verifications_count = 0
    pending_reports_count = 0
    if user and user.is_authenticated:
        try:
            from django.db.models import Q

            from communities.models import Community

            sidebar_communities = list(
                Community.objects.filter(
                    Q(owner=user) | Q(memberships__user=user)
                )
                .distinct()
                .order_by("name")[:8]
            )
        except Exception:
            sidebar_communities = []

    can_review_verification = bool(
        user and user.is_authenticated and user.has_capability("can_review_verification")
    )
    if can_review_verification:
        try:
            from .models import VerificationRequest

            pending_verifications_count = VerificationRequest.objects.filter(
                status=VerificationRequest.Status.PENDING
            ).count()
        except Exception:
            pending_verifications_count = 0

    can_moderate_content = bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.has_capability("can_moderate_content"))
    )
    if can_moderate_content:
        try:
            from posts.models import PostReport

            pending_reports_count = PostReport.objects.filter(
                status=PostReport.Status.PENDING
            ).count()
        except Exception:
            pending_reports_count = 0

    can_manage_platform = bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.has_capability("can_manage_roles"))
    )
    return {
        "user_can_use_app": bool(
            user
            and user.is_authenticated
            and (user.can_use_app or user.is_superuser or user.is_staff)
        ),
        "user_can_manage_backups": bool(
            user and user.is_authenticated and user.has_capability("can_manage_backups")
        ),
        "user_can_review_verification": can_review_verification,
        "user_can_moderate_content": can_moderate_content,
        "user_can_manage_platform": can_manage_platform,
        "pending_verifications_count": pending_verifications_count,
        "pending_reports_count": pending_reports_count,
        "sidebar_communities": sidebar_communities,
    }
