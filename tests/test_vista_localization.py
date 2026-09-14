"""Focused tests for the standalone VG VISTA localization bridge."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
import unittest

from hmi_app.vista_localization import (
    JalaliCalendarError,
    JalaliDate,
    PERSIAN_TRANSLATIONS,
    VistaLocalization,
    calendar_month_presentation,
    date_presentation,
    format_date,
    format_timestamp,
    gregorian_to_jalali,
    jalali_input_presentation,
    jalali_to_gregorian,
    localize_digits,
    parse_jalali_date,
    translation_info,
    week_bounds,
    week_presentation,
)


class VistaLocalizationTests(unittest.TestCase):
    def test_farsi_translation_uses_reviewed_catalogue_and_exposes_fallback(self) -> None:
        self.assertEqual("قبول", VistaLocalization("fa").tr("PASS"))
        self.assertEqual("رد", VistaLocalization("fa").translate("fail"))

        source = "A deliberately uncatalogued operator sentence"
        info = translation_info(source, language="fa-IR")
        self.assertEqual(source, info["text"])
        self.assertFalse(info["translated"])
        self.assertTrue(info["fallback"])

    def test_farsi_uses_operator_approved_mirror_base_term(self) -> None:
        translated_text = "\n".join(PERSIAN_TRANSLATIONS.values())
        self.assertGreaterEqual(translated_text.count("پایه آینه"), 10)
        self.assertEqual("عدم تشخیص پایه آینه", VistaLocalization("fa").tr("BASEPLATE NOT FOUND"))

    def test_farsi_digits_do_not_change_english_or_non_digits(self) -> None:
        self.assertEqual("۱۲,۳۴۵.۶۷ mm", localize_digits("12,345.67 mm", language="fa"))
        self.assertEqual("12,345.67 mm", localize_digits("12,345.67 mm", language="en"))

    def test_known_nowruz_and_screenshot_date_vectors(self) -> None:
        expected = {
            date(2017, 3, 20): JalaliDate(1395, 12, 30),
            date(2017, 3, 21): JalaliDate(1396, 1, 1),
            date(2021, 3, 20): JalaliDate(1399, 12, 30),
            date(2024, 3, 19): JalaliDate(1402, 12, 29),
            date(2024, 3, 20): JalaliDate(1403, 1, 1),
            date(2025, 3, 20): JalaliDate(1403, 12, 30),
            date(2025, 3, 21): JalaliDate(1404, 1, 1),
            date(2026, 9, 12): JalaliDate(1405, 6, 21),
        }
        for source, jalali in expected.items():
            with self.subTest(source=source):
                self.assertEqual(jalali, gregorian_to_jalali(source))

    def test_jalali_date_and_timestamp_formatting_keep_durable_source_separate(self) -> None:
        source = "2026-09-12T08:58:22"
        self.assertEqual(
            "۱۴۰۵/۰۶/۲۱",
            format_date(source, language="fa", use_jalali_calendar=True),
        )
        self.assertEqual(
            "۲۱ شهریور ۱۴۰۵",
            format_date(source, language="fa", use_jalali_calendar=True, long=True),
        )
        self.assertEqual(
            "۱۴۰۵/۰۶/۲۱ ۰۸:۵۸:۲۲",
            format_timestamp(source, language="fa", use_jalali_calendar=True),
        )

        presentation = date_presentation(source, language="fa", use_jalali_calendar=True)
        self.assertEqual(source, presentation["source"])
        self.assertEqual("2026-09-12", presentation["isoDate"])
        self.assertEqual("۱۴۰۵/۰۶/۲۱", presentation["dateText"])
        self.assertEqual("۰۸:۵۸:۲۲", presentation["timeText"])
        self.assertTrue(presentation["valid"])

    def test_weeks_always_run_from_saturday_through_friday_across_nowruz(self) -> None:
        start, end = week_bounds(date(2025, 3, 21))
        self.assertEqual(date(2025, 3, 15), start)
        self.assertEqual(date(2025, 3, 21), end)

        presentation = week_presentation(date(2025, 3, 21), language="fa", use_jalali_calendar=True)
        self.assertEqual("2025-03-15", presentation["start"])
        self.assertEqual("2025-03-21", presentation["end"])
        self.assertEqual("۱۴۰۳/۱۲/۲۵", presentation["startText"])
        self.assertEqual("۱۴۰۴/۰۱/۰۱", presentation["endText"])
        self.assertEqual("شنبه", presentation["weekdays"][0])
        self.assertEqual("جمعه", presentation["weekdays"][-1])

    def test_jalali_report_filter_input_returns_gregorian_iso_without_touching_history(self) -> None:
        parsed = parse_jalali_date("۱۴۰۵/۰۶/۲۱")
        self.assertEqual(JalaliDate(1405, 6, 21), parsed)
        self.assertEqual(date(2026, 9, 12), jalali_to_gregorian(parsed))

        presentation = jalali_input_presentation("1405/06/21")
        self.assertTrue(presentation["valid"])
        self.assertEqual("1405-06-21", presentation["jalaliIso"])
        self.assertEqual("2026-09-12", presentation["gregorianIso"])

        localization = VistaLocalization("fa", use_jalali_calendar=True)
        self.assertEqual("2026-09-12", localization.jalaliToGregorianIso("۱۴۰۵/۰۶/۲۱"))
        invalid = localization.jalaliInputPresentation("1404/12/30")
        self.assertFalse(invalid["valid"])
        self.assertEqual("", localization.jalaliToGregorianIso("1404/12/30"))

    def test_calendar_picker_uses_jalali_month_and_saturday_first_grid(self) -> None:
        month = calendar_month_presentation(
            "۱۴۰۵/۰۶/۲۱",
            language="fa",
            use_jalali_calendar=True,
        )
        self.assertEqual("شهریور ۱۴۰۵", month["title"])
        self.assertEqual("شنبه", month["weekdays"][0])
        self.assertEqual("جمعه", month["weekdays"][-1])
        self.assertEqual(42, len(month["days"]))
        self.assertEqual(5, date.fromisoformat(month["days"][0]["isoDate"]).weekday())
        selected = next(day for day in month["days"] if day["isoDate"] == "2026-09-12")
        self.assertEqual("۱۴۰۵/۰۶/۲۱", selected["inputText"])
        self.assertTrue(selected["inMonth"])

    def test_supported_calendar_conversion_round_trips_for_report_boundaries(self) -> None:
        for source in (
            date(1800, 1, 1),
            date(1900, 3, 21),
            date(2021, 9, 23),
            date(2025, 3, 20),
            date(2058, 3, 20),
            date(2256, 12, 31),
        ):
            with self.subTest(source=source):
                self.assertEqual(source, jalali_to_gregorian(gregorian_to_jalali(source)))

    def test_out_of_policy_jalali_dates_never_receive_a_guessed_conversion(self) -> None:
        with self.assertRaises(JalaliCalendarError):
            gregorian_to_jalali(date(1700, 1, 1))

        localization = VistaLocalization("fa", use_jalali_calendar=True)
        presentation = localization.datePresentation("1700-01-01")
        self.assertEqual("1700-01-01", presentation["source"])
        self.assertEqual("gregorian", presentation["calendar"])
        self.assertTrue(presentation["fallback"])
        self.assertTrue(presentation["error"])
        self.assertEqual("1700-01-01", localization.formatDate("1700-01-01"))

    def test_qml_bridge_settings_and_maps_are_primitive_only(self) -> None:
        localization = VistaLocalization("en", use_jalali_calendar="false")
        self.assertEqual("ltr", localization.textDirection)
        self.assertTrue(localization.setLanguage("Farsi"))
        self.assertTrue(localization.setUseJalaliCalendar(True))
        self.assertEqual("rtl", localization.textDirection)
        self.assertEqual(5, localization.weekStart)
        self.assertEqual(4, localization.weekEnd)
        self.assertEqual("شنبه", localization.weekdayOrder[0])

        presentation = localization.weekPresentation("2026-09-18")
        self.assertEqual("2026-09-12", presentation["start"])
        self.assertEqual("2026-09-18", presentation["end"])
        self.assertTrue(all(isinstance(value, (str, int, bool, list)) for value in presentation.values()))

    def test_all_qml_operator_labels_use_the_reviewed_farsi_catalogue(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        phrase_pattern = re.compile(r'trText\("([^\"]+)"\)')
        qml_phrases: set[str] = set()
        for qml_file in (repository_root / "hmi_app" / "qml").rglob("*.qml"):
            qml_phrases.update(phrase_pattern.findall(qml_file.read_text(encoding="utf-8")))

        catalogued = {source.casefold() for source in PERSIAN_TRANSLATIONS}
        missing = sorted(phrase for phrase in qml_phrases if phrase.casefold() not in catalogued)
        self.assertEqual([], missing)


if __name__ == "__main__":
    unittest.main()
