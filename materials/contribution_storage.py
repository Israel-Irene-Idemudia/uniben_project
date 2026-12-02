from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import Storage, storages
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateContributionStorage(Storage):
    """Resolve an explicitly private backend lazily, even with the feature off."""

    def backend(self):
        alias = getattr(settings, "CONTRIBUTION_PRIVATE_STORAGE_ALIAS", "")
        if not alias or alias == "default":
            raise ImproperlyConfigured("Configure a separate private contribution storage alias.")
        return storages[alias]

    def _open(self, name, mode="rb"):
        return self.backend().open(name, mode)

    def _save(self, name, content):
        return self.backend().save(name, content)

    def exists(self, name):
        return self.backend().exists(name)

    def delete(self, name):
        return self.backend().delete(name)

    def url(self, name):
        raise ValueError("Contribution files have no public URL.")
