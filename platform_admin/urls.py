from django.urls import path

from . import views

app_name = "platform_admin"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("users/", views.user_list, name="users"),
    path("users/<int:pk>/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/delete/", views.user_delete, name="user_delete"),
    path("users/<int:pk>/block/", views.user_block, name="user_block"),
    path("users/<int:pk>/unblock/", views.user_unblock, name="user_unblock"),
    path("roles/", views.role_list, name="roles"),
    path("roles/<int:pk>/", views.role_edit, name="role_edit"),
    path("communities/", views.community_list, name="communities"),
    path("communities/<int:pk>/", views.community_edit, name="community_edit"),
    path("communities/<int:pk>/delete/", views.community_delete, name="community_delete"),
    path("posts/", views.post_list, name="posts"),
    path("posts/<int:pk>/", views.post_edit, name="post_edit"),
    path("posts/<int:pk>/delete/", views.post_delete, name="post_delete"),
    path("posts/<int:pk>/hide/", views.post_toggle_hide, name="post_hide"),
    path("comments/", views.comment_list, name="comments"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
    path("comments/<int:pk>/hide/", views.comment_toggle_hide, name="comment_hide"),
    path("database/", views.database_metrics, name="database"),
    path("backups/", views.backup_list, name="backups"),
    path("backups/create/", views.backup_create, name="backup_create"),
    path("backups/upload/", views.backup_upload, name="backup_upload"),
    path("backups/<int:pk>/download/", views.backup_download, name="backup_download"),
    path("backups/<int:pk>/restore/", views.backup_restore, name="backup_restore"),
    path("backups/<int:pk>/delete/", views.backup_delete, name="backup_delete"),
    path("audit/", views.audit_list, name="audit"),
    path("archives/", views.archive_list, name="archives"),
    path("archives/run/", views.archive_run, name="archive_run"),
    path("archives/<int:pk>/download/", views.archive_download, name="archive_download"),
    path("archives/posts/<int:pk>/restore/", views.post_unarchive, name="post_unarchive"),
    path("maintenance/", views.maintenance_settings, name="maintenance"),
    path("maintenance/run/", views.maintenance_run_now, name="maintenance_run"),
]
