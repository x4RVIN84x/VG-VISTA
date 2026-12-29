from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_recipe_creation import RecipeCreationService
from hmi_app.vista_recipe_lifecycle import RecipeLifecycleService


class _Output:
    center_rel = (50.0, 30.0)
    angle = 0.0
    roi_live = (100, 200, 300, 200)
    stab_info = {
        "notch_frame": {
            "origin": (100.0, 200.0), "x_axis": (1.0, 0.0), "y_axis": (0.0, 1.0),
            "left_line": (0.0, 1.0, 50.0, 100.0),
            "right_line": (0.0, 1.0, 150.0, 100.0),
            "bottom_line": (1.0, 0.0, 100.0, 200.0),
        },
        "baseplate_fresh": True,
        "baseplate_held": False,
        "measurement_datum_valid": True,
        "baseplate_scale_frame": {"px_per_mm": 4.0},
    }


class RecipeLifecycleServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        root = Path(self._temporary.name)
        self.recipes_root = root / "recipes"
        self.manager = RecipeManager(str(self.recipes_root))
        self.creation = RecipeCreationService(self.manager)
        self.lifecycle = RecipeLifecycleService(self.manager, data_directory=root / "station_data")
        self.assertTrue(self.creation.create("New Product").created)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def test_capture_then_finalize_writes_a_complete_recipe(self) -> None:
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        source = {"baseplate_width_mm": 20.4, "baseplate_height_mm": 26.5, "tolerance_mm": {"x": 9, "y": 9, "angle": 9}}

        captured = self.lifecycle.capture_golden("New Product", frame, _Output(), source)

        self.assertTrue(captured.succeeded)
        config_path = self.recipes_root / "New Product" / "golden_config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual("GOLDEN_CAPTURED", config["setup_state"])
        self.assertTrue((config_path.parent / "golden.png").is_file())
        self.assertNotIn("tolerance_mm", config)
        self.assertEqual(4.0, config["px_per_mm"])
        self.assertEqual([0.0, 1.0, 50.0, 100.0], config["inner_border_lines"]["left"])

        config["tolerance_mm"] = {"x": 0.2, "y": 0.3, "angle": 1.0}
        config["tolerance_px"] = {"x": 0.8, "y": 1.2, "angle": 1.0}
        config_path.write_text(json.dumps(config), encoding="utf-8")
        finalized = self.lifecycle.finalize("New Product")

        self.assertTrue(finalized.succeeded)
        saved = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertTrue(saved["production_ready"])
        self.assertFalse(saved["setup_required"])

    def test_recapturing_golden_preserves_recipe_tolerances(self) -> None:
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        source = {"baseplate_width_mm": 20.4, "baseplate_height_mm": 26.5}
        self.assertTrue(self.lifecycle.capture_golden("New Product", frame, _Output(), source).succeeded)
        config_path = self.recipes_root / "New Product" / "golden_config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        expected_limits = {"x": 0.2, "y": 0.3, "angle": 1.0}
        config["tolerance_mm"] = expected_limits
        config["tolerance_px"] = {"x": 0.8, "y": 1.2, "angle": 1.0}
        config_path.write_text(json.dumps(config), encoding="utf-8")

        recaptured = self.lifecycle.capture_golden("New Product", frame, _Output(), source)

        self.assertTrue(recaptured.succeeded)
        self.assertIn("preserved", recaptured.message)
        saved = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(expected_limits, saved["tolerance_mm"])
        self.assertEqual({"x": 0.8, "y": 1.2, "angle": 1.0}, saved["tolerance_px"])

    def test_retire_moves_recipe_out_of_the_active_root(self) -> None:
        removed = self.lifecycle.retire("New Product")

        self.assertTrue(removed.succeeded)
        self.assertFalse((self.recipes_root / "New Product").exists())
        self.assertEqual([], self.manager.list_recipes())

    def test_retained_plate_or_invalid_datum_cannot_become_a_golden(self) -> None:
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        config_path = self.recipes_root / "New Product" / "golden_config.json"
        before = config_path.read_bytes()
        for evidence in (
            {"baseplate_fresh": False, "baseplate_held": True},
            {"measurement_datum_valid": False},
        ):
            with self.subTest(evidence=evidence):
                output = _Output()
                output.stab_info = {**deepcopy(_Output.stab_info), **evidence}

                result = self.lifecycle.capture_golden("New Product", frame, output, {})

                self.assertFalse(result.succeeded)
                self.assertEqual(before, config_path.read_bytes())
                self.assertFalse((config_path.parent / "golden.png").exists())

    def test_failed_debug_geometry_does_not_supply_a_capture_datum(self) -> None:
        output = _Output()
        output.stab_info = deepcopy(_Output.stab_info)
        notch = output.stab_info.pop("notch_frame")
        output.stab_info["current_dark_debug"] = {"ok": False, "notch_frame": notch}

        result = self.lifecycle.capture_golden(
            "New Product", np.zeros((80, 120, 3), dtype=np.uint8), output, {}
        )

        self.assertFalse(result.succeeded)
        self.assertIn("fitted notch", result.message)


if __name__ == "__main__":
    unittest.main()
