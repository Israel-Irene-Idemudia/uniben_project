"""Explicit Lagos wall-clock fields; persistence and global settings stay UTC."""
from django import forms
from django.utils import timezone
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")


class LagosSplitDateTimeWidget(forms.SplitDateTimeWidget):
    def decompress(self, value):
        with timezone.override(LAGOS):
            return super().decompress(value)


class LagosSplitDateTimeField(forms.SplitDateTimeField):
    widget = LagosSplitDateTimeWidget

    def __init__(self, *args, **kwargs):
        if not kwargs.get("help_text"):
            kwargs["help_text"] = "Africa/Lagos time (UTC+1)."
        super().__init__(*args, **kwargs)

    def compress(self, data_list):
        with timezone.override(LAGOS):
            return super().compress(data_list)


class LagosDateTimeField(forms.DateTimeField):
    def __init__(self, *args, **kwargs):
        if not kwargs.get("help_text"):
            kwargs["help_text"] = "Africa/Lagos time (UTC+1); explicit offsets are accepted."
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        with timezone.override(LAGOS):
            return super().to_python(value)

    def prepare_value(self, value):
        with timezone.override(LAGOS):
            return super().prepare_value(value)
