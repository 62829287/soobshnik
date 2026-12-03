
from __future__ import annotations

from django.db import models

from .encryption import decrypt_value, encrypt_value


class EncryptedTextField(models.TextField):

    description = "Encrypted text"

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        return decrypt_value(value)

    def to_python(self, value):
        if value is None:
            return value

        if isinstance(value, str) and value.startswith("gAAAA"):
            try:
                return decrypt_value(value)
            except ValueError:
                return value
        return value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None or value == "":
            return value

        if isinstance(value, str) and value.startswith("gAAAA"):
            return value
        return encrypt_value(str(value))
