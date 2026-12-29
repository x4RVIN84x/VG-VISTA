"""Focused behavioural checks for the QML controller's safe UI state."""

from __future__ import annotations

import os
from pathlib import Path
import json
import shutil
import tempfile
from time import monotonic, sleep
import unittest

# Match the QML smoke test so this module can run before it in discovery.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QSize
import numpy as np

from hmi_app.vista_backend import VistaController


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class VistaControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self._old_data_directory = os.environ.get("VG_VISTA_DATA_DIR")
        os.environ["VG_VISTA_DATA_DIR"] = self._temporary_directory.name
        self.controller = VistaController(REPOSITORY_ROOT)

    def tearDown(self) -> None:
        self.controller.shutdown()
        if self._old_data_directory is None:
            os.environ.pop("VG_VISTA_DATA_DIR", None)
        else:
            os.environ["VG_VISTA_DATA_DIR"] = self._old_data_directory
        self._temporary_directory.cleanup()

    def test_decision_field_moves_from_neutral_to_pass_vertex(self) -> None:
        neutral = self.controller.decisionField
        self.assertAlmostEqual(neutral["passWeight"], 1 / 3)
        self.assertAlmostEqual(neutral["failWeight"], 1 / 3)
        self.assertAlmostEqual(neutral["baseplateWeight"], 1 / 3)

        self.controller._confidence_scores = {"PASS": 0.40, "FAIL": 0.0, "BASEPLATE": 0.0}
        toward_pass = self.controller.decisionField
        # 40% PASS evidence remains 60% neutral, so the marker is partway to
        # PASS rather than jumping straight to its vertex.
        self.assertAlmostEqual(toward_pass["passWeight"], 0.60)
        self.assertAlmostEqual(toward_pass["failWeight"], 0.20)
        self.assertAlmostEqual(toward_pass["baseplateWeight"], 0.20)
        self.assertNotEqual(toward_pass["color"], neutral["color"])

    def test_auto_start_respects_manual_camera_ownership(self) -> None:
        self.controller._manual_busy = True

        self.controller.startInspection()

        self.assertFalse(self.controller.cameraConnecting)
        self.assertFalse(self.controller.running)
        self.assertFalse(self.controller.manualTestAvailable)
        self.assertIn("Manual diagnostic", self.controller.statusText)

    def test_entering_calibration_pauses_auto_but_keeps_camera_ready(self) -> None:
        self.controller._running = True
        self.controller._camera_ready = True
        self.controller._camera_connecting = True
        self.controller._camera_start_requested = True

        self.controller.enterCalibrationMode()

        self.assertFalse(self.controller.running)
        self.assertFalse(self.controller.cameraConnecting)
        self.assertTrue(self.controller.cameraReady)
        self.assertIn("paused automatically", self.controller.calibrationMessage)
        self.assertIn("live calibration preview", self.controller.cameraMessage)

    def test_process_preview_tracks_live_frames_and_compares_a_frozen_frame(self) -> None:
        controller = self.controller
        controller.enterCalibrationMode()
        self.assertEqual(controller.calibrationViewMode, "OVERLAY")
        controller.openCalibrationRecipe("Samand_FieldTest")
        frame = controller._calibration_saved_recipe.golden_bgr.copy()

        class CameraFeed:
            latest = (1, frame)

            def take_latest_frame(self):
                return self.latest

        feed = CameraFeed()
        controller._camera_worker = feed
        controller._camera_ready = True

        def publish_and_receive():
            controller._publish_standby_preview()
            deadline = monotonic() + 5
            while controller._processing_job is not None and monotonic() < deadline:
                self.app.processEvents()
                sleep(0.005)
            self.assertIsNone(controller._processing_job)

        try:
            controller.setCalibrationViewMode("PROC")
            controller.setCalibrationProcessingStage("notch_raw_mask")
            publish_and_receive()
            first = controller._processing_output
            self.assertTrue(controller.calibrationProcessing["stageReady"])
            mask = first.stab_info["current_dark_debug"]["dbg"]["mask_raw"]
            image = controller.image_provider.requestImage("live", QSize(), QSize())
            self.assertEqual((image.width(), image.height()), (mask.shape[1], mask.shape[0]))
            self.assertEqual(bytes(image.constBits())[:mask.shape[1]], mask[0].tobytes())

            feed.latest = (2, np.full_like(frame, 120))
            publish_and_receive()
            self.assertIsNot(controller._processing_output, first)
            self.assertFalse(controller._processing_output.stab_info["current_dark_debug"]["ok"])
            controller.setCalibrationProcessingStage("notch_component")
            self.assertFalse(controller.calibrationProcessing["stageReady"])

            feed.latest = (3, frame)
            controller.setCalibrationProcessingSource("FROZEN")
            controller.setCalibrationProcessingValue("frit_threshold_bias", 60)
            publish_and_receive()
            adjusted = controller._processing_output
            adjusted_mask = adjusted.proc_payload["feeds"]["notch_raw_mask"]["image"]
            feed.latest = (4, np.zeros_like(frame))
            publish_and_receive()
            self.assertIs(controller._processing_output, adjusted)
            controller.showSavedCalibrationProcessing(True)
            publish_and_receive()
            saved = controller._processing_output
            np.testing.assert_array_equal(saved.raw_bgr, adjusted.raw_bgr)
            self.assertFalse(np.array_equal(saved.proc_payload["feeds"]["notch_raw_mask"]["image"], adjusted_mask))
            self.assertNotIn("frit_threshold_bias", controller._calibration_saved_recipe.cfg)

            controller.setCalibrationViewMode("OVERLAY")
            controller._publish_standby_preview()
            self.assertEqual(controller.calibrationProcessing["source"], "LIVE")
            self.assertNotIn("frit_threshold_bias", controller._calibration_engine.recipe.cfg)
            self.assertEqual(controller.calibrationProcessing["draft"]["frit_threshold_bias"], 60)
        finally:
            controller._camera_worker = None

    def test_processing_save_merges_only_tuning_into_the_selected_recipe(self) -> None:
        root = Path(self._temporary_directory.name) / "processing_workspace"
        recipe = root / "recipes" / "Samand_FieldTest"
        shutil.copytree(REPOSITORY_ROOT / "recipes" / recipe.name, recipe)
        config_path = recipe / "golden_config.json"
        original = json.loads(config_path.read_bytes())
        controller = VistaController(root)
        try:
            controller.enterCalibrationMode()
            controller.setCalibrationProcessingValue("rectangular_canny_high", 150)
            controller.setCalibrationProcessingValue("canny_high", 180)  # Legacy profile is inactive.
            self.assertEqual(json.loads(config_path.read_bytes()), original)
            self.assertEqual(controller.calibrationProcessing["draft"], {"rectangular_canny_high": 150})
            controller.saveCalibrationProcessing()
            self.assertEqual(json.loads(config_path.read_bytes()), {**original, "rectangular_canny_high": 150})
            self.assertEqual(controller._engine.recipe.cfg["rectangular_canny_high"], 150)
            self.assertEqual(controller.calibrationProcessing["draft"], {})
        finally:
            controller.shutdown()

    def test_new_recipe_workspace_stays_out_of_auto_mode_until_golden_capture(self) -> None:
        workspace_root = Path(self._temporary_directory.name) / "recipe_workspace"
        (workspace_root / "recipes").mkdir(parents=True)
        isolated_controller = VistaController(workspace_root)
        try:
            isolated_controller.createRecipe("New Product")

            self.assertTrue(isolated_controller.recipeCreationResult["created"])
            self.assertIn("New Product", isolated_controller.recipes)
            self.assertTrue(isolated_controller.recipeCreationResult["setupRequired"])

            isolated_controller.selectRecipe("New Product")

            self.assertEqual(isolated_controller.currentRecipe, "")
            self.assertEqual(isolated_controller.statusCode, "SETUP_REQUIRED")
            self.assertIn("awaiting golden capture", isolated_controller.statusText)
        finally:
            isolated_controller.shutdown()

    def test_jalali_custom_range_converts_only_the_query_boundaries(self) -> None:
        self.controller._settings_service.update(language="fa", use_jalali_calendar=True)

        self.controller.setReportCustomRange("۱۴۰۵/۰۶/۲۱", "1405/06/22")

        self.assertEqual(self.controller._report_custom_start, "2026-09-12")
        self.assertEqual(self.controller._report_custom_end, "2026-09-13")
        self.assertEqual(self.controller.reportCustomStart, "۱۴۰۵/۰۶/۲۱")
        self.assertEqual(self.controller.reportCustomEnd, "۱۴۰۵/۰۶/۲۲")


if __name__ == "__main__":
    unittest.main()
