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
        if request.query_params.get("format") == "json":
            path = path.with_suffix(".json")
        if not path.exists():
            alt = Path(backup.file_path).with_suffix(".json")
            if alt.exists():
                path = alt
            else:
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
