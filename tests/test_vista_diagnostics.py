"""Raw exports reuse the camera and never change recipe or inspection data."""

from __future__ import annotations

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

from hmi_app.vista_backend import VistaController


class FakeCameraWorker:
    def __init__(self, frame=None):
        self.frame = frame

    def take_latest_frame(self):
        return 42, self.frame


class VistaDiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "repository"
        (self.root / "recipes").mkdir(parents=True)
        self.data_directory = Path(self.temporary.name) / "data"
        self.environment = mock.patch.dict(os.environ, {"VG_VISTA_DATA_DIR": str(self.data_directory)})
        self.environment.start()
        self.controller = VistaController(self.root)
        # Do not process Qt events: no deferred warm-up opens real hardware.
        self.controller._current_recipe = "Existing Auto Recipe"
        self.controller._calibration_recipe = "Samand_FieldTest"
        recipe_directory = self.root / "recipes" / "Samand_FieldTest"
        recipe_directory.mkdir()
        (recipe_directory / "golden_config.json").write_text(
            '{"setup_required": true, "golden_image_path": null}', encoding="utf-8"
        )

    def tearDown(self):
        self.controller._camera_worker = None
        self.controller.shutdown()
        self.environment.stop()
        self.temporary.cleanup()

    def protected_files(self):
        return {
            str(path): path.read_bytes()
            for directory in (self.root / "recipes", self.data_directory)
            for path in directory.rglob("*") if path.is_file()
        }

    def test_absent_camera_or_frame_does_not_write(self):
        before = self.protected_files()
        self.assertEqual(self.controller.saveDiagnosticFrame(), "")
        self.assertIn("not ready", self.controller.diagnosticMessage)
        self.controller._camera_worker = FakeCameraWorker()
        self.controller._camera_ready = True
        self.assertEqual(self.controller.saveDiagnosticFrame(), "")
        self.assertIn("no live camera frame", self.controller.diagnosticMessage)
        self.assertFalse((self.root / "output").exists())
        self.assertEqual(self.protected_files(), before)

    def test_export_copies_exact_bgr_pixels_and_preserves_runtime_and_files(self):
        frame = np.zeros((4, 5, 3), dtype=np.uint8)
        frame[:, :2] = (12, 31, 240)
        frame[:, 2:] = (233, 67, 19)
        expected = frame.copy()
        worker = FakeCameraWorker(frame)
        self.controller._camera_worker = worker
        self.controller._camera_ready = True
        self.controller._running = True
        before_files = self.protected_files()
        before_calibration = self.controller.calibrationMessage
        before_report = self.controller.lastSaved
        before_status = self.controller.statusText
        before_snapshot = self.controller.calibration
        real_encode = cv2.imencode

        def encode_after_shared_buffer_changes(extension, copied_frame):
            self.assertFalse(np.shares_memory(copied_frame, worker.frame))
            worker.frame[:] = 0
            return real_encode(extension, copied_frame)

        with mock.patch("hmi_app.vista_backend.cv2.imencode", side_effect=encode_after_shared_buffer_changes):
            saved_path = Path(self.controller.saveDiagnosticFrame())

        np.testing.assert_array_equal(cv2.imread(str(saved_path)), expected)
        metadata = json.loads(saved_path.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["frame_sequence"], 42)
        self.assertEqual((metadata["width"], metadata["height"]), (5, 4))
        self.assertEqual(metadata["auto_recipe"], "Existing Auto Recipe")
        self.assertEqual(metadata["calibration_recipe"], "Samand_FieldTest")
        self.assertTrue(metadata["exported_at_utc"].endswith("+00:00"))
        self.assertEqual(saved_path.parent, self.root / "output" / "diagnostics")
        self.assertEqual(self.protected_files(), before_files)
        self.assertEqual(self.controller.calibrationMessage, before_calibration)
        self.assertEqual(self.controller.calibration, before_snapshot)
        self.assertEqual(self.controller.lastSaved, before_report)
        self.assertEqual(self.controller.statusText, before_status)
        self.assertTrue(self.controller.running)
        self.assertIs(self.controller._camera_worker, worker)

        another_path = Path(self.controller.saveDiagnosticFrame())
        self.assertNotEqual(another_path, saved_path)
        self.assertEqual(len(list(saved_path.parent.iterdir())), 4)

    def test_failed_metadata_write_removes_only_incomplete_export(self):
        self.controller._camera_worker = FakeCameraWorker(np.zeros((4, 5, 3), dtype=np.uint8))
        self.controller._camera_ready = True
        first_path = Path(self.controller.saveDiagnosticFrame())
        first_bytes = first_path.read_bytes()
        before_files = self.protected_files()
        with mock.patch("hmi_app.vista_backend.json.dump", side_effect=OSError("test disk full")):
            self.assertEqual(self.controller.saveDiagnosticFrame(), "")
        self.assertIn("test disk full", self.controller.diagnosticMessage)
        self.assertEqual(first_path.read_bytes(), first_bytes)
        self.assertEqual(len(list(first_path.parent.iterdir())), 2)
        self.assertEqual(self.protected_files(), before_files)


if __name__ == "__main__":
    unittest.main()
