from django.http import FileResponse, Http404
from pathlib import Path

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import CanManageBackups

from .models import DatabaseBackup
from .serializers import DatabaseBackupCreateSerializer, DatabaseBackupSerializer
from . import services


class DatabaseBackupViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = DatabaseBackup.objects.select_related("created_by").all()
    serializer_class = DatabaseBackupSerializer
    permission_classes = [CanManageBackups]

    def create(self, request, *args, **kwargs):
        serializer = DatabaseBackupCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            backup = serializer.save()
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            DatabaseBackupSerializer(backup, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        backup = self.get_object()
        path = Path(backup.file_path)
        if not path.exists():
            raise Http404("Файл бэкапа не найден")
        return FileResponse(path.open("rb"), as_attachment=True, filename=path.name)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        backup = self.get_object()
        if request.data.get("confirm") != "RESTORE":
            return Response(
                {"detail": "Передайте confirm=RESTORE"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mode = request.data.get("mode", "auto")
        try:
            result = services.restore_database_backup(
                user=request.user,
                backup=backup,
                mode=mode,
            )
        except Exception as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)

    @action(detail=False, methods=["post"], url_path="upload")
    def upload(self, request):
        uploaded = request.FILES.get("backup_file") or request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Передайте backup_file"}, status=status.HTTP_400_BAD_REQUEST)
        note = request.data.get("note", "")
        do_restore = str(request.data.get("do_restore", "")).lower() in {"1", "true", "yes"}
        if do_restore and request.data.get("confirm") != "RESTORE":
            return Response(
                {"detail": "Передайте confirm=RESTORE"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            if do_restore:
                result = services.restore_uploaded_backup(
                    user=request.user,
                    uploaded_file=uploaded,
                    note=note,
                )
                return Response(result)
            backup = services.register_uploaded_backup(
                user=request.user,
                uploaded_file=uploaded,
                note=note,
            )
            return Response(
                DatabaseBackupSerializer(backup, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        except Exception as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
