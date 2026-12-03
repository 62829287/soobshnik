from rest_framework import serializers

from .models import DatabaseBackup
from . import services


class DatabaseBackupSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True)

    class Meta:
        model = DatabaseBackup
        fields = (
            "id",
            "created_by",
            "created_by_name",
            "file_name",
            "file_size",
            "status",
            "error_message",
            "note",
            "created_at",
            "finished_at",
        )
        read_only_fields = fields


class DatabaseBackupCreateSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)

    def create(self, validated_data):
        return services.create_database_backup(
            user=self.context["request"].user,
            note=validated_data.get("note", ""),
        )
