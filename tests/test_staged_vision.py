"""An uncaptured product never borrows another product's vision reference."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np
from PySide6.QtGui import QGuiApplication

from hmi_app.staged_vision import load_staged_vision_recipe
from hmi_app.vista_backend import VistaController


class StagedVisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "repository"
        auto_directory = self.root / "recipes" / "A_Existing"
        auto_directory.mkdir(parents=True)
        self.auto_config = {
            "golden_image_path": "golden.png",
            "baseplate_roi": [12, 34, 210, 170],
            "registration_roi": [20, 30, 600, 400],
            "expected_center": [105, 85],
            "expected_angle": 3.5,
            "expected_notch_frame": {"dx": 22, "dy": 110},
            "inner_border_lines": {"left": [1, 2, 3, 4]},
            "px_per_mm": 9.5,
            "baseplate_width_mm": 20.4,
            "baseplate_height_mm": 26.5,
            "tolerance_mm": {"x": 1, "y": 1, "angle": 1},
            "notch_segmentation_mode": "other_product_mode",
        }
        (auto_directory / "golden_config.json").write_text(json.dumps(self.auto_config), encoding="utf-8")
        cv2.imwrite(str(auto_directory / "golden.png"), np.zeros((720, 1280, 3), dtype=np.uint8))
        self.environment = mock.patch.dict(os.environ, {
            "VG_VISTA_DATA_DIR": str(Path(self.temporary.name) / "workstation")
        })
        self.environment.start()
        self.controller = VistaController(self.root)
        self.samand_directory = self.root / "recipes" / "Samand_FieldTest"
        self.samand_directory.mkdir()
        self.samand_path = self.samand_directory / "golden_config.json"
        self.staged = {
            "recipe_name": "Samand_FieldTest",
            "setup_required": True,
            "setup_state": "AWAITING_GOLDEN_CAPTURE",
            "production_ready": False,
            "golden_image_path": None,
            "tolerance_mm": {"x": None, "y": None, "angle": None},
        }
        self.write_staged(self.staged)
        self.controller._calibration_recipe = "Samand_FieldTest"

    def tearDown(self):
        self.controller.shutdown()
        self.environment.stop()
        self.temporary.cleanup()

    def write_staged(self, configuration):
        self.samand_path.write_text(json.dumps(configuration), encoding="utf-8")

    def test_selected_empty_recipe_gets_its_own_defaults_without_auto_mutation(self):
        auto_recipe = self.controller._engine.recipe
        before_config = deepcopy(auto_recipe.cfg)
        self.controller._engine._frame_i = 91
        self.controller._engine._stable_have = 5
        before_file = self.samand_path.read_bytes()

        self.controller._configure_calibration_engine()

        staged_recipe = self.controller._calibration_engine.recipe
        self.assertEqual(staged_recipe.name, "Samand_FieldTest")
        self.assertEqual(Path(staged_recipe.config_path), self.samand_path)
        self.assertEqual(Path(staged_recipe.recipe_dir), self.samand_directory)
        self.assertEqual(staged_recipe.golden_image_path, "")
        self.assertFalse(staged_recipe.golden_bgr.any())
        self.assertEqual(staged_recipe.golden_bgr.shape, (720, 1280, 3))
        self.assertTrue(staged_recipe.cfg["setup_required"])
        self.assertFalse(staged_recipe.cfg["production_ready"])
        self.assertEqual(staged_recipe.cfg["notch_segmentation_mode"], "dark_region")
        self.assertEqual(staged_recipe.cfg["baseplate_candidate_mode"], "rectangular")
        for field in ("baseplate_roi", "registration_roi", "expected_center", "expected_angle",
                      "expected_notch_frame", "inner_border_lines", "px_per_mm",
                      "baseplate_width_mm", "baseplate_height_mm"):
            self.assertNotIn(field, staged_recipe.cfg)
        self.assertEqual(staged_recipe.cfg["tolerance_mm"], self.staged["tolerance_mm"])
        self.assertIs(self.controller._engine.recipe, auto_recipe)
        self.assertEqual(auto_recipe.cfg, before_config)
        self.assertEqual(self.controller.currentRecipe, "A_Existing")
        self.assertEqual(self.controller._engine._frame_i, 91)
        self.assertEqual(self.controller._engine._stable_have, 5)
        self.assertEqual(self.samand_path.read_bytes(), before_file)

    def test_selected_processing_settings_win_over_generic_defaults(self):
        self.staged.update({
            "notch_segmentation_mode": "frit_envelope",
            "notch_blur_ksize": 31,
            "notch_threshold_bias": 8.0,
            "baseplate_candidate_mode": "rectangular",
        })
        self.write_staged(self.staged)
        recipe = load_staged_vision_recipe(self.controller._recipe_manager, "Samand_FieldTest")
        for field in ("notch_segmentation_mode", "notch_blur_ksize", "notch_threshold_bias"):
            self.assertEqual(recipe.cfg[field], self.staged[field])
        self.assertEqual(recipe.cfg["notch_close_ksize"], 19)
        self.assertEqual(recipe.cfg["notch_open_ksize"], 7)

    def test_invalid_json_never_falls_back_to_auto_or_captures_it(self):
        self.samand_path.write_text("{invalid JSON", encoding="utf-8")
        auto_recipe = self.controller._engine.recipe
        self.controller._configure_calibration_engine()
        self.assertIsNone(self.controller._calibration_engine.recipe)
        self.assertEqual(self.controller.calibrationResultCode, "SETUP_REQUIRED")
        self.assertIn("could not be loaded", self.controller.calibrationStatus)
        self.assertIs(self.controller._engine.recipe, auto_recipe)
        with mock.patch.object(self.controller._recipe_lifecycle_service, "capture_golden") as capture:
            self.controller.captureGoldenReference()
        capture.assert_not_called()

    def test_missing_configured_golden_does_not_become_a_staged_placeholder(self):
        self.staged["golden_image_path"] = "missing.png"
        self.write_staged(self.staged)
        self.assertIsNone(load_staged_vision_recipe(self.controller._recipe_manager, "Samand_FieldTest"))
        self.controller._configure_calibration_engine()
        self.assertIsNone(self.controller._calibration_engine.recipe)
        self.assertIn("could not be loaded", self.controller.calibrationStatus)

    def test_unmarked_config_and_traversal_are_not_staged(self):
        self.staged.pop("setup_required")
        self.write_staged(self.staged)
        self.assertIsNone(load_staged_vision_recipe(self.controller._recipe_manager, "Samand_FieldTest"))
        with self.assertRaises(ValueError):
            load_staged_vision_recipe(self.controller._recipe_manager, "../Samand_FieldTest")


if __name__ == "__main__":
    unittest.main()
