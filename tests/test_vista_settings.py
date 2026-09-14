"""Tests for durable, validated QML workstation preferences."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from hmi_app.vista_settings import DEFAULT_NAVIGATION_ORDER, VistaSettings, VistaSettingsService


class VistaSettingsServiceTests(unittest.TestCase):
    def test_preferences_are_normalised_and_survive_reload(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "vista_settings.json"
            service = VistaSettingsService(path)

            saved = service.update(
                language="Farsi",
                use_jalali_calendar="yes",
                alarm_sound_enabled="off",
                reduce_alarm_flashing=True,
                decision_confirmation_seconds=9.0,
                clear_station_seconds=0.1,
                control_size_percent=123,
                navigation_order=("reports", "auto", "reports", "unknown"),
            )

            self.assertEqual("fa", saved.language)
            self.assertTrue(saved.use_jalali_calendar)
            self.assertFalse(saved.alarm_sound_enabled)
            self.assertTrue(saved.reduce_alarm_flashing)
            self.assertEqual(5.0, saved.decision_confirmation_seconds)
            self.assertEqual(1.0, saved.clear_station_seconds)
            self.assertEqual(125, saved.control_size_percent)
            self.assertEqual(("reports", "auto", "calibration", "manual", "options"), saved.navigation_order)
            self.assertTrue(path.exists())

            reloaded = VistaSettingsService(path).settings
            self.assertEqual(saved, reloaded)

            with path.open(encoding="utf-8") as source:
                payload = json.load(source)
            self.assertEqual("fa", payload["language"])
            self.assertIsInstance(payload["navigation_order"], list)

    def test_invalid_file_falls_back_without_pretending_it_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "vista_settings.json"
            path.write_text("not valid json", encoding="utf-8")

            service = VistaSettingsService(path)

            self.assertEqual(VistaSettings(), service.settings)
            self.assertIn("Could not read workstation settings", service.load_error)
            self.assertEqual(("reports", "auto", "calibration", "manual", "options"), service.move_navigation_item("reports", -5).navigation_order)

    def test_navigation_validation_keeps_every_required_page_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            service = VistaSettingsService(Path(directory) / "vista_settings.json")

            saved = service.set_navigation_order(("options", "options", "bogus"))

            self.assertEqual("options", saved.navigation_order[0])
            self.assertEqual(set(DEFAULT_NAVIGATION_ORDER), set(saved.navigation_order))
            self.assertEqual(len(DEFAULT_NAVIGATION_ORDER), len(saved.navigation_order))


if __name__ == "__main__":
    unittest.main()
