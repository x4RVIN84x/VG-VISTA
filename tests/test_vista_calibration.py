from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_calibration import CalibrationFacade


class VistaCalibrationFacadeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.recipes_root = Path(self._temp_dir.name) / "recipes"
        recipe_dir = self.recipes_root / "Approved_Recipe"
        recipe_dir.mkdir(parents=True)
        self.config_path = recipe_dir / "golden_config.json"
        self.config = {
            "golden_image_path": "golden.png",
            "px_per_mm": 4.0,
            "baseplate_width_mm": 20.4,
            "baseplate_height_mm": 26.5,
            "tolerance_mm": {"x": 1.25, "y": 2.5, "angle": 1.5},
            "tolerance_px": {"x": 5.0, "y": 10.0, "angle": 1.5},
            "expected_notch_frame": {
                "frame_dx": 10.0,
                "frame_dy": 20.0,
                "relative_angle": 0.3,
            },
        }
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")
        self.assertTrue(cv2.imwrite(str(recipe_dir / "golden.png"), np.zeros((24, 32, 3), dtype=np.uint8)))
        self.facade = CalibrationFacade(RecipeManager(str(self.recipes_root)))

    def tearDown(self) -> None:
        self._temp_dir.cleanup()

    def test_snapshot_exposes_recipe_specific_physical_limits(self) -> None:
        snapshot = self.facade.snapshot("Approved_Recipe")

        self.assertTrue(snapshot["available"])
        self.assertTrue(snapshot["readOnly"])
        self.assertEqual(snapshot["golden"]["imageWidthPx"], 32)
        self.assertEqual(snapshot["tolerances"]["source"], "physical_mm")
        self.assertTrue(snapshot["tolerances"]["inspectionReady"])
        self.assertEqual(snapshot["tolerances"]["xMm"], 1.25)
        self.assertEqual(snapshot["tolerances"]["xPx"], 5.0)
        self.assertEqual(snapshot["tolerances"]["yPx"], 10.0)
        self.assertEqual(snapshot["reference"]["model"], "notch_frame")

    def test_tolerance_preview_never_writes_the_recipe(self) -> None:
        before = self.config_path.read_text(encoding="utf-8")

        preview = self.facade.preview_tolerances(
            "Approved_Recipe", x_mm=2.0, y_mm=3.0, angle_deg=2.5
        )

        self.assertTrue(preview["valid"])
        self.assertFalse(preview["wouldWrite"])
        self.assertEqual(preview["pixelEquivalent"]["xPx"], 8.0)
        self.assertEqual(preview["pixelEquivalent"]["yPx"], 12.0)
        self.assertEqual(before, self.config_path.read_text(encoding="utf-8"))

    def test_legacy_pixel_recipe_requires_physical_limit_migration(self) -> None:
        self.config.pop("tolerance_mm")
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")

        snapshot = self.facade.snapshot("Approved_Recipe")

        self.assertEqual(snapshot["tolerances"]["state"], "migration_required")
        self.assertFalse(snapshot["tolerances"]["configured"])
        self.assertTrue(snapshot["tolerances"]["inspectionReady"])


if __name__ == "__main__":
    unittest.main()
