from django.apps import AppConfig


class XpConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "xp"
    verbose_name = "XP ledger"

    def ready(self):
        from . import badge_signals  # noqa: F401
        from rewards import level_signals  # noqa: F401
