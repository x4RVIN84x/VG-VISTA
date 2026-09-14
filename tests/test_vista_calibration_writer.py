from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_calibration_writer import CalibrationToleranceWriter


class CalibrationToleranceWriterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.recipes_root = self.root / "recipes"
        self.audit_root = self.root / "workstation_data"
        self.recipe_dir = self.recipes_root / "Approved_Recipe"
        self.recipe_dir.mkdir(parents=True)
        self.config_path = self.recipe_dir / "golden_config.json"
        self.config = {
            "golden_image_path": "golden.png",
            "baseplate_px_per_mm": 3.25,
            "baseplate_scale": {"px_per_mm": 3.25, "mm_per_px": 1.0 / 3.25},
            "tolerance_mm": {"x": 1.0, "y": 1.5, "angle": 2.0},
            "tolerance_px": {"x": 3.25, "y": 4.875, "angle": 2.0},
            "golden_image_metadata": {"captured_by": "approved workflow", "keep": True},
            "notch_threshold_bias": 7.5,
            "expected_notch_frame": {"frame_dx": 10.0, "frame_dy": 20.0, "relative_angle": 0.1},
        }
        self.config_path.write_text(json.dumps(self.config, indent=2), encoding="utf-8")
        self.golden_path = self.recipe_dir / "golden.png"
        self.assertTrue(cv2.imwrite(str(self.golden_path), np.zeros((24, 32, 3), dtype=np.uint8)))
        self.writer = CalibrationToleranceWriter(
            RecipeManager(str(self.recipes_root)), data_directory=self.audit_root
        )

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def test_save_updates_only_tolerances_and_keeps_backup_audit(self) -> None:
        before_config_bytes = self.config_path.read_bytes()
        before_golden_bytes = self.golden_path.read_bytes()

        result = self.writer.save_tolerances(
            "Approved_Recipe", x_mm=2.0, y_mm=3.5, angle_deg=1.25, actor="operator-a"
        )

        self.assertTrue(result.saved)
        self.assertTrue(result.audit_complete)
        self.assertEqual({"x": 2.0, "y": 3.5, "angle": 1.25}, result.values_mm)
        self.assertEqual({"x": 6.5, "y": 11.375, "angle": 1.25}, result.values_px)
        self.assertEqual(before_golden_bytes, self.golden_path.read_bytes())

        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual({"x": 2.0, "y": 3.5, "angle": 1.25}, saved["tolerance_mm"])
        self.assertEqual({"x": 6.5, "y": 11.375, "angle": 1.25}, saved["tolerance_px"])
        self.assertEqual(self.config["golden_image_metadata"], saved["golden_image_metadata"])
        self.assertEqual(self.config["notch_threshold_bias"], saved["notch_threshold_bias"])
        self.assertEqual(self.config["expected_notch_frame"], saved["expected_notch_frame"])

        self.assertEqual(before_config_bytes, Path(result.backup_path).read_bytes())
        audit = json.loads(Path(result.audit_path).read_text(encoding="utf-8"))
        self.assertEqual("committed", audit["state"])
        self.assertEqual("operator-a", audit["actor"])
        self.assertEqual(saved["tolerance_mm"], audit["after"]["toleranceMm"])
        self.assertEqual(saved["tolerance_px"], audit["after"]["tolerancePx"])

    def test_invalid_values_leave_recipe_and_audit_unchanged(self) -> None:
        before = self.config_path.read_bytes()

        result = self.writer.save_tolerances(
            "Approved_Recipe", x_mm=0, y_mm=2.0, angle_deg=999.0
        )

        self.assertFalse(result.saved)
        self.assertIn("X tolerance", " ".join(result.errors))
        self.assertIn("Angle tolerance", " ".join(result.errors))
        self.assertEqual(before, self.config_path.read_bytes())
        self.assertFalse((self.audit_root / "calibration_audit").exists())

    def test_missing_scale_refuses_to_write_a_misleading_pixel_cache(self) -> None:
        config = dict(self.config)
        config.pop("baseplate_px_per_mm")
        config.pop("baseplate_scale")
        self.config_path.write_text(json.dumps(config), encoding="utf-8")
        before = self.config_path.read_bytes()

        result = self.writer.save_tolerances(
            "Approved_Recipe", x_mm=2.0, y_mm=2.0, angle_deg=2.0
        )

        self.assertFalse(result.saved)
        self.assertIn("no calibrated pixel scale", result.message)
        self.assertEqual(before, self.config_path.read_bytes())

    def test_legacy_nested_configuration_is_resolved_and_updated(self) -> None:
        nested_dir = self.recipes_root / "Legacy_Product" / "configs" / "Approved_Set"
        nested_dir.mkdir(parents=True)
        nested_config = dict(self.config)
        (nested_dir / "golden_config.json").write_text(json.dumps(nested_config), encoding="utf-8")
        self.assertTrue(cv2.imwrite(str(nested_dir / "golden.png"), np.zeros((10, 10, 3), dtype=np.uint8)))

        result = self.writer.save_tolerances(
            "Legacy_Product", config_name="Approved_Set", x_mm=4.0, y_mm=5.0, angle_deg=6.0
        )

        self.assertTrue(result.saved)
        self.assertEqual("Approved_Set", result.configuration)
        saved = json.loads((nested_dir / "golden_config.json").read_text(encoding="utf-8"))
        self.assertEqual({"x": 13.0, "y": 16.25, "angle": 6.0}, saved["tolerance_px"])

    def test_refuses_a_recipe_path_that_resolves_outside_the_recipe_root(self) -> None:
        outside_dir = self.root / "outside"
        outside_dir.mkdir()
        outside_config = outside_dir / "golden_config.json"
        outside_config.write_text(json.dumps(self.config), encoding="utf-8")
        self.assertTrue(cv2.imwrite(str(outside_dir / "golden.png"), np.zeros((10, 10, 3), dtype=np.uint8)))
        before = outside_config.read_bytes()

        result = self.writer.save_tolerances(
            "../outside", x_mm=2.0, y_mm=2.0, angle_deg=2.0
        )

        self.assertFalse(result.saved)
        self.assertIn("outside the recipes directory", " ".join(result.errors))
        self.assertEqual(before, outside_config.read_bytes())


if __name__ == "__main__":
    unittest.main()
