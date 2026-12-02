from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        # Import signals to register them
        import accounts.signals  # noqa: F401
        import accounts.verification_signals  # noqa: F401
