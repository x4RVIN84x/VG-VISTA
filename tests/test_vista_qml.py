"""Smoke tests for the standalone VG VISTA QML shell.

The test deliberately keeps the camera closed.  It proves that a packaged
workstation can build the QML interface, its image provider, and the durable
report store without requiring a connected inspection camera.
"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
from time import monotonic, sleep
import unittest
from unittest import mock


# This must be set before importing any Qt GUI modules on a build agent.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest

from hmi_app.vista_app import StartupState, _load_bundled_fonts, _windowed_override
from hmi_app.vista_backend import VistaController
from hmi_app.vista_metadata import qml_directory


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class VistaQmlSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.latin_font_family, cls.persian_font_family = _load_bundled_fonts(cls.app)

    def test_packaged_fonts_load(self) -> None:
        self.assertEqual(self.latin_font_family, "Inter")
        self.assertEqual(self.persian_font_family, "Vazirmatn")

    def test_qml_shell_loads_without_a_camera(self) -> None:
        with tempfile.TemporaryDirectory() as data_directory:
            original_data_directory = os.environ.get("VG_VISTA_DATA_DIR")
            os.environ["VG_VISTA_DATA_DIR"] = data_directory
            # Keep the hardware closed while exercising the real preview worker.
            with mock.patch.object(VistaController, "_warm_camera"):
                controller = VistaController(REPOSITORY_ROOT)
            startup = StartupState(windowed=False)
            startup.set_stage(0.92, "Rendering operator interface")
            engine = QQmlApplicationEngine()
            try:
                engine.addImageProvider("inspection", controller.image_provider)
                engine.rootContext().setContextProperty("vista", controller)
                engine.rootContext().setContextProperty("i18n", controller.localization)
                engine.rootContext().setContextProperty("startup", startup)
                engine.rootContext().setContextProperty("vgLatinFontFamily", self.latin_font_family)
                engine.rootContext().setContextProperty("vgPersianFontFamily", self.persian_font_family)
                engine.load(QUrl.fromLocalFile(str(qml_directory() / "Main.qml")))
                self.assertTrue(engine.rootObjects(), "VG VISTA QML did not create a root object")
                root = engine.rootObjects()[0]
                self.assertFalse(root.property("developerWindowed"))
                splash = root.findChild(QObject, "startupSplash")
                self.assertIsNotNone(splash, "VG VISTA startup splash was not created")
                self.assertAlmostEqual(float(splash.property("progress")), 0.92)
                self.assertEqual(splash.property("stage"), "Rendering operator interface")
                startup.finish()
                self.app.processEvents()
                self.assertTrue(splash.property("complete"))
                root.setProperty("currentPage", 1)
                calibration = root.findChild(QObject, "calibrationPage")
                self.assertIsNotNone(calibration)
                self.assertEqual(controller.calibrationViewMode, "OVERLAY")
                calibration.setProperty("workflowMode", 1)
                controller.openCalibrationRecipe("Samand_FieldTest")
                controller.setCalibrationViewMode("PROC")
                controller.setCalibrationProcessingSource("GOLDEN")
                controller._publish_standby_preview()
                deadline = monotonic() + 5
                while controller._processing_job is not None and monotonic() < deadline:
                    self.app.processEvents()
                    sleep(0.005)
                self.app.processEvents()
                picker = calibration.findChild(QObject, "calibrationProcessStagePicker")
                self.assertGreater(picker.property("count"), 4)
                self.assertTrue(controller.calibrationProcessing["stageReady"])

                # Repeater delegates belong to the visual tree, not the QObject tree.
                items = [root.contentItem()]
                while items:
                    item = items.pop()
                    if item.objectName() == "processingSlider_rectangular_canny_low":
                        break
                    items.extend(item.childItems())
                else:
                    self.fail("The rectangle edge threshold slider was not created")
                item.forceActiveFocus()
                QTest.keyClick(root, Qt.Key.Key_Right)
                self.assertEqual(controller.calibrationProcessing["draft"], {"rectangular_canny_low": 36})
                self.assertEqual(controller.calibrationProcessing["stage"], "base_edges")
            finally:
                for root_object in engine.rootObjects():
                    root_object.setProperty("visible", False)
                    root_object.deleteLater()
                engine.deleteLater()
                controller.shutdown()
                self.app.processEvents()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                if original_data_directory is None:
                    os.environ.pop("VG_VISTA_DATA_DIR", None)
                else:
                    os.environ["VG_VISTA_DATA_DIR"] = original_data_directory


class VistaStartupStateTests(unittest.TestCase):
    def test_startup_state_is_monotonic_and_finishes_explicitly(self) -> None:
        startup = StartupState(windowed=False)

        startup.set_stage(0.60, "Inspection services initialised")
        startup.set_stage(0.25, "Stale stage")

        self.assertAlmostEqual(startup.progress, 0.60)
        self.assertEqual(startup.stage, "Inspection services initialised")
        self.assertFalse(startup.complete)

        startup.finish()

        self.assertEqual(startup.progress, 1.0)
        self.assertEqual(startup.stage, "Ready")
        self.assertTrue(startup.complete)

    def test_windowed_mode_requires_the_explicit_developer_value(self) -> None:
        with mock.patch.dict(os.environ, {"VG_VISTA_WINDOWED": "1"}, clear=False):
            self.assertTrue(_windowed_override())
        with mock.patch.dict(os.environ, {"VG_VISTA_WINDOWED": "true"}, clear=False):
            self.assertFalse(_windowed_override())


if __name__ == "__main__":
    unittest.main()
