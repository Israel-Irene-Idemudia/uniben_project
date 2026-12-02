from datetime import datetime, timezone
from django.test import SimpleTestCase
from common.forms import LagosDateTimeField, LagosSplitDateTimeField, LagosSplitDateTimeWidget


class LagosAuthoringTests(SimpleTestCase):
    def test_split_midnight_lagos_is_previous_utc_day(self):
        value = LagosSplitDateTimeField().clean(["2026-11-03", "00:00:00"])
        self.assertEqual(value.astimezone(timezone.utc), datetime(2026, 11, 2, 23, tzinfo=timezone.utc))

    def test_widget_displays_lagos_wall_clock_and_round_trips(self):
        original = datetime(2026, 11, 2, 23, tzinfo=timezone.utc)
        date, clock = LagosSplitDateTimeWidget().decompress(original)
        self.assertEqual(str(date), "2026-11-03")
        self.assertEqual(str(clock), "00:00:00")
        self.assertEqual(LagosSplitDateTimeField().clean([date, clock]), original)

    def test_single_field_naive_is_lagos_and_explicit_offsets_are_preserved(self):
        field = LagosDateTimeField()
        expected = datetime(2026, 11, 2, 23, tzinfo=timezone.utc)
        self.assertEqual(field.clean("2026-11-03 00:00:00"), expected)
        self.assertEqual(field.clean("2026-11-02T23:00:00+00:00"), expected)
