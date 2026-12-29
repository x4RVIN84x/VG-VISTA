"""Inspection and golden capture must use current geometry, not temporal holds."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import roi_stablizer
from hmi_app.core.engine import QCPreviewEngine
from hmi_app.core.recipe_manager import RecipeManager


def _notch_frame():
    return {
        "origin": (90.0, 100.0), "x_axis": (1.0, 0.0), "y_axis": (0.0, -1.0),
        "width": 100.0, "y_span": 60.0, "angle_deg": 0.0,
        "left_line": (0.0, 1.0, 40.0, 50.0),
        "right_line": (0.0, 1.0, 140.0, 50.0),
        "bottom_line": (1.0, 0.0, 90.0, 100.0),
    }


def _valid_stabilizer_info():
    return {
        "ok": True, "current_anchor_method": "dark_region_bottom_frame",
        "current_dark_debug": {"ok": True},
        "current_notch_frame": _notch_frame(), "golden_notch_frame": _notch_frame(),
    }


class EngineEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((120, 180, 3), dtype=np.uint8)
        self.config = {
            "roi": [0, 0, 180, 120], "baseplate_roi": [0, 0, 180, 120],
            "registration_roi": [0, 0, 180, 120],
            "inner_border_lines": {"left": [0, 1, 40, 50], "right": [0, 1, 140, 50], "bottom": [1, 0, 90, 100]},
            "expected_center": [90.0, 60.0], "expected_angle": 0.0,
            "expected_notch_frame": {"dx": 0.0, "dy": 40.0, "relative_angle": 0.0},
            "tolerance_px": {"x": 3.0, "y": 3.0, "angle": 2.0},
        }
        self.engine = QCPreviewEngine()
        self.engine.set_recipe(SimpleNamespace(cfg=self.config, golden_bgr=self.frame.copy()))
        self.engine.settings.stable_need = 1
        self.engine.settings.stab_every_n = 1
        self.engine.settings.show_stab = False
        self.engine.settings.show_baseplate = False
        self.detector = patch("hmi_app.core.engine.detect_baseplate").start()
        self.detector.return_value = ((90.0, 60.0), 0.0, None, {"fresh_candidate": True, "held": False})
        self.stabilizer = patch("hmi_app.core.engine.roi_stablizer.stabilize_rois_using_saved_inner_border_lines").start()
        self.stabilizer.return_value = ([(0, 0, 180, 120)], _valid_stabilizer_info())
        patch("hmi_app.core.engine._build_live_roi_from_notch_frame", return_value=(None, None, "test", None)).start()
        self.addCleanup(patch.stopall)

    def test_failed_notch_never_uses_roi_relative_acceptance(self):
        self.stabilizer.return_value = (None, {"ok": False, "reason": "notch_clipped"})

        output = self.engine.process_frame(self.frame)

        self.assertEqual("SEARCH", output.state)
        self.assertIn("NOTCH DATUM UNAVAILABLE", output.status_text)
        self.assertNotIn("inspection_metrics", output.stab_info)
        self.assertFalse(output.stab_info["measurement_datum_valid"])
        self.assertFalse(output.stab_info["measurement_valid"])
        self.assertEqual(0, self.engine._stable_have)

    def test_expired_notch_and_malformed_axes_never_supply_measurements(self):
        self.assertEqual("PASS", self.engine.process_frame(self.frame).state)
        self.engine.settings.stab_every_n = 0

        expired = self.engine.process_frame(self.frame)

        self.assertEqual("SEARCH", expired.state)
        self.assertNotIn("current_offset_px", expired.stab_info)
        self.engine.settings.stab_every_n = 1
        malformed = _valid_stabilizer_info()
        malformed["current_notch_frame"]["x_axis"] = (float("nan"), 0.0)
        self.stabilizer.return_value = ([(0, 0, 180, 120)], malformed)
        self.assertEqual("SEARCH", self.engine.process_frame(self.frame).state)

    def test_held_plate_clears_previous_result_between_notch_checks(self):
        self.engine.settings.stab_every_n = 6
        first = self.engine.process_frame(self.frame)
        self.assertEqual("PASS", first.state)
        self.assertIn("current_offset_px", first.stab_info)
        self.detector.return_value = (
            (90.0, 60.0), 0.0, None,
            {"baseplate_hysteresis": {"held": True}},
        )

        held = self.engine.process_frame(self.frame)

        self.assertEqual("SEARCH", held.state)
        self.assertIsNone(held.center_rel)
        self.assertFalse(held.stab_info["baseplate_fresh"])
        self.assertTrue(held.detector_dbg["held"])
        for key in ("inspection_metrics", "current_offset_px", "current_notch_measure", "current_notch_measure_mm"):
            self.assertNotIn(key, held.stab_info)
        self.assertEqual(0, self.engine._stable_have)

    def test_staged_product_detects_its_current_frame_without_borrowed_acceptance(self):
        self.config.update(setup_required=True, notch_segmentation_mode="frit_envelope")
        self.engine.recipe.golden_bgr = np.full((40, 40, 3), 255, dtype=np.uint8)
        self.config.pop("inner_border_lines")
        self.config.pop("expected_notch_frame")

        output = self.engine.process_frame(self.frame)

        self.assertEqual("SETUP", output.state)
        self.assertTrue(output.stab_info["measurement_datum_valid"])
        self.assertTrue(output.stab_info["baseplate_fresh"])
        self.assertFalse(output.stab_info["measurement_valid"])
        self.assertNotIn("inspection_metrics", output.stab_info)
        arguments = self.stabilizer.call_args.kwargs
        self.assertIs(arguments["golden_img"], self.frame)
        self.assertIs(arguments["current_img"], self.frame)
        self.assertEqual("frit_envelope", arguments["notch_segmentation_mode"])
        self.assertFalse(arguments["prefer_solid_edge"])
        self.assertEqual(self.frame.shape, output.raw_bgr.shape)

    def test_legacy_recipe_keeps_explicit_roi_relative_measurement(self):
        self.config.pop("expected_notch_frame")
        self.config.pop("inner_border_lines")

        output = self.engine.process_frame(self.frame)

        self.assertEqual("PASS", output.state)
        self.assertTrue(output.stab_info["measurement_valid"])
        self.assertEqual("legacy", self.detector.call_args.kwargs["candidate_mode"])
        self.assertNotIn("expected_size_px", self.detector.call_args.kwargs)

    def test_empty_staged_recipe_uses_full_actual_frame_without_any_golden(self):
        self.config.clear()
        self.config.update(setup_required=True, notch_segmentation_mode="frit_envelope")
        self.engine.set_recipe(SimpleNamespace(cfg=self.config, golden_bgr=None))

        output = self.engine.process_frame(self.frame)

        self.assertEqual("SETUP", output.state)
        self.assertEqual((0, 0, 180, 120), output.roi_live)
        arguments = self.stabilizer.call_args.kwargs
        self.assertEqual((0, 0, 180, 120), arguments["registration_roi_golden"])
        self.assertEqual({}, arguments["golden_inner_lines_abs"])
        self.assertEqual([(0, 0, 180, 120)], arguments["rois_golden"])
        self.assertIs(self.frame, arguments["golden_img"])
        self.assertNotIn("inspection_metrics", output.stab_info)

    def test_rectangular_profile_receives_physical_shape_and_saved_pixel_size(self):
        self.config.update(baseplate_candidate_mode="rectangular", baseplate_width_mm=20.0, baseplate_height_mm=25.0, px_per_mm=4.0)

        self.engine.process_frame(self.frame)

        arguments = self.detector.call_args.kwargs
        self.assertEqual("rectangular", arguments["candidate_mode"])
        self.assertEqual((80.0, 100.0), arguments["expected_size_px"])
        self.assertEqual(1.25, arguments["expected_aspect"])
        self.assertTrue(arguments["return_debug"])


class NotchModeForwardingTests(unittest.TestCase):
    def test_frit_mode_reaches_both_golden_and_current_detectors(self):
        frame = np.zeros((120, 180, 3), dtype=np.uint8)
        with patch("roi_stablizer.detector.detect_notch_dark_region_frame_local") as detect:
            detect.return_value = {"ok": True, "notch_frame": deepcopy(_notch_frame())}

            moved, info = roi_stablizer.stabilize_rois_using_saved_inner_border_lines(
                current_img=frame, golden_img=frame.copy(),
                registration_roi_golden=(0, 0, 180, 120),
                golden_inner_lines_abs={}, rois_golden=[(60, 30, 60, 60)],
                notch_segmentation_mode="frit_envelope", prefer_solid_edge=False,
            )

        self.assertIsNotNone(moved)
        self.assertTrue(info["ok"])
        self.assertEqual(2, detect.call_count)
        self.assertTrue(all(call.kwargs["segmentation_mode"] == "frit_envelope" for call in detect.call_args_list))

    def test_failed_frit_datum_cannot_silently_become_legacy_dot_lines(self):
        frame = np.zeros((120, 180, 3), dtype=np.uint8)
        with patch("roi_stablizer.detector.detect_notch_dark_region_frame_local", return_value={"ok": False, "reason": "clipped"}), patch("roi_stablizer.detector.detect_inner_border_lines_edges_local") as legacy:
            moved, info = roi_stablizer.stabilize_rois_using_saved_inner_border_lines(
                current_img=frame, golden_img=frame.copy(),
                registration_roi_golden=(0, 0, 180, 120),
                golden_inner_lines_abs={}, rois_golden=[(60, 30, 60, 60)],
                notch_segmentation_mode="frit_envelope", prefer_solid_edge=True,
            )

        self.assertIsNone(moved)
        self.assertFalse(info["ok"])
        legacy.assert_not_called()


class SavedRecipeEngineRegressionTests(unittest.TestCase):
    def test_j4_and_207_saved_goldens_keep_valid_notch_relative_inspections(self):
        manager = RecipeManager(str(Path(__file__).resolve().parents[1] / "recipes"))
        for name in ("C920PRO_J4_TEST", "C920PRO_207_BSTEST"):
            with self.subTest(recipe=name):
                recipe = manager.load(name)
                engine = QCPreviewEngine()
                engine.set_recipe(recipe)
                engine.settings.stable_need = 1

                output = engine.process_frame(recipe.golden_bgr)

                self.assertEqual("PASS", output.state, output.status_text)
                self.assertTrue(output.stab_info["measurement_datum_valid"])
                self.assertTrue(output.stab_info["baseplate_fresh"])
                self.assertTrue(output.stab_info["measurement_valid"])


if __name__ == "__main__":
    unittest.main()
