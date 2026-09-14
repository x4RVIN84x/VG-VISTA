"""Focused contract tests for the QML Reports facade."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from hmi_app.core.report_store import ReportStore
from hmi_app.vista_reports import VistaReportsFacade


class VistaReportsFacadeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.store = ReportStore(Path(self._temporary_directory.name) / "history.sqlite3")
        self.facade = VistaReportsFacade(self.store)
        self.now = datetime(2026, 9, 12, 13, 30)

        self.store.record_result(
            result="PASS",
            recipe="Alpha",
            timestamp=datetime(2026, 9, 12, 1, 5),
        )
        self.store.record_result(
            result="FAIL",
            recipe="Alpha",
            cause="X + Y",
            metrics=[
                {"label": "X OFFSET", "passed": False, "direction": "positive"},
                {"label": "Y OFFSET", "passed": False, "direction": "negative"},
            ],
            timestamp=datetime(2026, 9, 12, 12, 10),
        )
        self.store.record_result(
            result="FAIL",
            recipe="Beta",
            cause="BASEPLATE NOT FOUND",
            timestamp=datetime(2026, 9, 11, 9, 0),
        )

    def tearDown(self) -> None:
        self._temporary_directory.cleanup()

    def test_today_snapshot_is_qml_ready_and_preserves_signed_failure_detail(self) -> None:
        dashboard = self.facade.snapshot(
            "daily",
            configured_recipes=["Gamma", "Alpha"],
            now=self.now,
        )

        self.assertEqual(dashboard["range"]["key"], "today")
        self.assertEqual(dashboard["range"]["granularity"], "hour")
        self.assertEqual(dashboard["summary"], {"total": 2, "pass": 1, "fail": 1, "pass_rate": 50.0})
        self.assertEqual(dashboard["recipes"], ["All recipes", "Alpha", "Beta", "Gamma"])
        self.assertEqual(
            dashboard["failure_causes"],
            [
                {"label": "X", "count": 1, "category": "X", "color": "#D2042D"},
                {"label": "Y", "count": 1, "category": "Y", "color": "#E97451"},
            ],
        )
        self.assertEqual(
            dashboard["failure_breakdown"],
            [
                {
                    "label": "X",
                    "category": "X",
                    "color": "#D2042D",
                    "positive": 1,
                    "negative": 0,
                    "zero": 0,
                    "other": 0,
                    "zero_other": 0,
                    "total": 1,
                },
                {
                    "label": "Y",
                    "category": "Y",
                    "color": "#E97451",
                    "positive": 0,
                    "negative": 1,
                    "zero": 0,
                    "other": 0,
                    "zero_other": 0,
                    "total": 1,
                },
            ],
        )
        self.assertEqual(len(dashboard["timeline"]), 24)
        noon = dashboard["timeline"][12]
        self.assertEqual(noon["label"], "12:00")
        self.assertEqual(noon["total"], 1)
        self.assertEqual(noon["segments"]["X"], 1)
        self.assertEqual(dashboard["events"][0]["result"], "FAIL")
        self.assertEqual(dashboard["events"][0]["cause_color"], "#D2042D")

    def test_custom_range_is_inclusive_and_recipe_filter_is_applied(self) -> None:
        dashboard = self.facade.snapshot(
            "custom_range",
            recipe="Beta",
            custom_start="2026-09-12",
            custom_end="2026-09-10",
            now=self.now,
        )

        self.assertEqual(dashboard["range"]["start"], "2026-09-10T00:00:00")
        self.assertEqual(dashboard["range"]["end"], "2026-09-13T00:00:00")
        self.assertEqual(dashboard["range"]["granularity"], "day")
        self.assertEqual(dashboard["recipe"], "Beta")
        self.assertEqual(dashboard["summary"]["total"], 1)
        self.assertEqual(dashboard["failure_causes"][0]["category"], "BASEPLATE NOT FOUND")
        self.assertEqual(dashboard["failure_causes"][0]["color"], "#80461B")

    def test_invalid_range_and_missing_custom_dates_fail_loudly(self) -> None:
        with self.assertRaises(ValueError):
            self.facade.resolve_range("shift")
        with self.assertRaises(ValueError):
            self.facade.resolve_range("custom", custom_start="2026-09-12")

    def test_week_range_supports_saturday_through_friday_workstations(self) -> None:
        report_range = self.facade.resolve_range(
            "weekly",
            week_start=5,
            now=datetime(2026, 9, 16, 8, 0),
        )

        self.assertEqual(report_range.start, datetime(2026, 9, 12))
        self.assertEqual(report_range.end, datetime(2026, 9, 19))
        self.assertEqual(report_range.granularity, "day")

    def test_jalali_month_and_year_use_real_solar_boundaries(self) -> None:
        month = self.facade.snapshot("month", calendar_system="jalali", now=self.now)
        year = self.facade.snapshot("year", calendar_system="jalali", now=self.now)

        self.assertEqual(month["range"]["start"], "2026-08-23T00:00:00")
        self.assertEqual(month["range"]["end"], "2026-09-23T00:00:00")
        self.assertEqual(year["range"]["start"], "2026-03-21T00:00:00")
        self.assertEqual(year["range"]["end"], "2027-03-21T00:00:00")
        self.assertEqual(len(year["timeline"]), 12)


if __name__ == "__main__":
    unittest.main()
