from django.urls import path

from . import views

app_name = "posts"

urlpatterns = [
    path("", views.feed, name="feed"),
    path("create/", views.post_create, name="create"),
    path("reports/", views.reports_queue, name="reports_queue"),
    path("reports/<int:pk>/", views.report_detail, name="report_detail"),
    path("<int:pk>/", views.post_detail, name="detail"),
    path("<int:pk>/like/", views.post_like, name="like"),
    path("<int:pk>/comment/", views.post_comment, name="comment"),
    path("<int:pk>/delete/", views.post_delete, name="delete"),
    path("<int:pk>/report/", views.post_report, name="report"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
]
