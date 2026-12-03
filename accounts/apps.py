from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Аккаунты"

    def ready(self):
        from django.core.mail import utils as mail_utils

        mail_utils.DNS_NAME.get_fqdn = lambda: "soobshchnik.local"
