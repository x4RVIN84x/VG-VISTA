"""QML-facing runtime for the standalone VG VISTA application.

The controller deliberately owns the camera and inspection lifecycle outside
QML.  The declarative UI receives properties and frames only; it cannot drive
the conveyor or access PLC transport code directly.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from threading import Event, RLock
import time
from typing import Any, Optional
from uuid import uuid4

import cv2

from PySide6.QtCore import QObject, Property, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QImage
from PySide6.QtQuick import QQuickImageProvider

from hmi_app.core.engine import QCPreviewEngine
from hmi_app.core.models import QCFrameOutput, Recipe
from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.core.report_store import ReportStore
from hmi_app.io.camera import OpenCVCamera
from hmi_app.plc import (
    InspectionOutcome,
    InspectionPlcService,
    InspectionTelemetry,
    LiveInspectionState,
    build_decision_from_output,
    build_live_telemetry,
)
from hmi_app.vista_metadata import (
    AUTHOR,
    PRODUCT_NAME,
    PRODUCT_SUBTITLE,
    PRODUCT_VERSION,
    RELEASE_DATE,
    workstation_data_directory,
)
from hmi_app.vista_calibration import CalibrationFacade
from hmi_app.vista_calibration_writer import CalibrationToleranceWriter
from hmi_app.vista_localization import VistaLocalization
from hmi_app.vista_recipe_creation import RecipeCreationService
from hmi_app.vista_recipe_lifecycle import RecipeLifecycleService
from hmi_app.staged_vision import load_staged_vision_recipe
from hmi_app.vista_processing import control_groups, process_stages
from hmi_app.vista_reports import VistaReportsFacade
from hmi_app.vista_settings import VistaSettingsPersistenceError, VistaSettingsService


class VistaFrameProvider(QQuickImageProvider):
    """Thread-safe QML image provider for the latest processed camera frame."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._lock = RLock()
        self._image = QImage(1280, 720, QImage.Format.Format_RGB32)
        self._image.fill(QColor("#101820"))

    def set_bgr_frame(self, frame: Any) -> None:
        if frame is None:
            return
        try:
            if frame.ndim == 2:
                gray = frame.copy(order="C")
                height, width = gray.shape
                image = QImage(gray.data, width, height, width, QImage.Format.Format_Grayscale8).copy()
            else:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                height, width, channels = rgb.shape
                image = QImage(rgb.data, width, height, channels * width, QImage.Format.Format_RGB888).copy()
        except Exception:
            return
        with self._lock:
            self._image = image

    def requestImage(self, _image_id, size, requested_size):  # noqa: N802 - Qt callback spelling
        with self._lock:
            image = self._image.copy()
        if requested_size.isValid() and not requested_size.isEmpty():
            image = image.scaled(
                requested_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image


class VistaCameraWorker(QThread):
    """Own one OpenCV capture session outside the QML/UI thread.

    Opening a USB/DirectShow camera can take a noticeable amount of time on a
    workstation.  Keeping both opening and capture in this worker means the
    operator receives immediate feedback from Start instead of a frozen UI.
    The controller polls only the most recent frame, deliberately dropping
    stale frames rather than allowing a queued-frame backlog to develop.
    """

    connected = Signal()
    failed = Signal(str)
    frameUnavailable = Signal(str)  # noqa: N815 - QML-facing signal spelling

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._stop_requested = Event()
        self._lock = RLock()
        self._latest_frame: Any = None
        self._frame_sequence = 0
        self._camera: Optional[OpenCVCamera] = None

    def stop(self) -> None:
        """Ask the capture loop to exit without blocking the interface."""

        self._stop_requested.set()
        # `VideoCapture.read()` can be waiting in a backend driver.  Releasing
        # the handle is the best-effort way to wake that call during shutdown;
        # the worker still owns the normal final release in ``run``.
        with self._lock:
            camera = self._camera
        if camera is not None:
            camera.release()

    def take_latest_frame(self) -> tuple[int, Any]:
        """Return the most recent camera frame and its monotonically rising id."""

        with self._lock:
            return self._frame_sequence, self._latest_frame

    def run(self) -> None:
        camera: Optional[OpenCVCamera] = None
        try:
            camera = OpenCVCamera(index=0, width=1280, height=720, fps=30, use_dshow=True)
        except Exception as exc:
            self.failed.emit(str(exc))
            return

        with self._lock:
            self._camera = camera
        self.connected.emit()

        consecutive_failures = 0
        try:
            while not self._stop_requested.is_set():
                ok, frame = camera.read()
                if ok and frame is not None:
                    consecutive_failures = 0
                    with self._lock:
                        self._latest_frame = frame
                        self._frame_sequence += 1
                    continue

                consecutive_failures += 1
                if consecutive_failures == 12:
                    self.frameUnavailable.emit("Camera read failed")
                self.msleep(12)
        finally:
            camera.release()
            with self._lock:
                self._camera = None
                self._latest_frame = None


class VistaManualCaptureWorker(QThread):
    """Capture one diagnostic frame without borrowing Auto Mode's camera loop."""

    captured = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._stop_requested = Event()
        self._lock = RLock()
        self._camera: Optional[OpenCVCamera] = None

    def stop(self) -> None:
        self._stop_requested.set()
        with self._lock:
            camera = self._camera
        if camera is not None:
            camera.release()

    def run(self) -> None:
        camera: Optional[OpenCVCamera] = None
        try:
            camera = OpenCVCamera(index=0, width=1280, height=720, fps=30, use_dshow=True)
            with self._lock:
                self._camera = camera
            # The first DirectShow frame can be stale or unavailable while a
            # USB camera settles.  A bounded retry keeps the test deliberate
            # without freezing the QML interface.
            for _attempt in range(18):
                if self._stop_requested.is_set():
                    return
                ok, frame = camera.read()
                if ok and frame is not None:
                    self.captured.emit(frame)
                    return
                self.msleep(25)
            self.failed.emit("Camera did not provide a diagnostic frame")
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if camera is not None:
                camera.release()
            with self._lock:
                self._camera = None


class VistaController(QObject):
    """A production-safe initial QML bridge over the existing vision backend."""

    recipesChanged = Signal()
    inspectionChanged = Signal()
    imageVersionChanged = Signal()
    reportSummaryChanged = Signal()
    reportDataChanged = Signal()
    calibrationChanged = Signal()
    calibrationDataChanged = Signal()
    processingControlsChanged = Signal()
    processingChanged = Signal()
    _processingFinished = Signal(int, object)
    settingsChanged = Signal()
    manualTestChanged = Signal()
    diagnosticChanged = Signal()

    def __init__(self, repo_root: str | Path, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._repo_root = Path(repo_root)
        self._recipe_manager = RecipeManager(recipes_root=str(self._repo_root / "recipes"))
        self._recipe_creation_service = RecipeCreationService(self._recipe_manager)
        self._recipe_lifecycle_service = RecipeLifecycleService(
            self._recipe_manager,
            data_directory=workstation_data_directory(),
        )
        self._engine = QCPreviewEngine()
        # Calibration gets its own engine so live setup diagnostics can run
        # without touching Auto Mode confidence, reporting, or PLC state.
        self._calibration_engine = QCPreviewEngine()
        self._processing_engine = QCPreviewEngine()
        self._processing_engine.settings.stable_need = 1
        self._processing_engine.settings.stab_every_n = 1
        self._processing_engine.settings.compute_proc = True
        self._processing_engine.settings.render_proc_overview = False
        self._processing_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calibration-process")
        self._processing_job: Optional[Future[QCFrameOutput]] = None
        self._processing_revision = 0
        self._processingFinished.connect(self._receive_processing_frame, Qt.ConnectionType.QueuedConnection)
        self._report_store = ReportStore(workstation_data_directory() / "inspection_history.sqlite3")
        self._reports_facade = VistaReportsFacade(self._report_store)
        self._calibration_facade = CalibrationFacade(self._recipe_manager)
        self._calibration_writer = CalibrationToleranceWriter(
            self._recipe_manager,
            data_directory=workstation_data_directory(),
        )
        self._settings_service = VistaSettingsService(parent=self)
        self._settings_service.changed.connect(self._on_settings_service_changed)
        initial_settings = self._settings_service.settings
        self._localization = VistaLocalization(
            initial_settings.language,
            use_jalali_calendar=initial_settings.use_jalali_calendar,
            parent=self,
        )
        self._plc_service = InspectionPlcService.disabled()
        self._plc_service.start()
        self._camera_worker: Optional[VistaCameraWorker] = None
        self._camera_connecting = False
        self._camera_ready = False
        self._camera_start_requested = False
        self._shutting_down = False
        self._last_camera_frame_sequence = 0
        self._last_preview_frame_sequence = 0
        self._manual_capture_worker: Optional[VistaManualCaptureWorker] = None
        self._manual_busy = False
        self._manual_status = "Ready for a one-shot diagnostic capture"
        self._manual_result_code = "READY"
        self._manual_metrics: list[dict[str, Any]] = []
        self._manual_view_mode = "OVERLAY"
        self._diagnostic_message = "Save a raw diagnostic frame with Ctrl+Shift+D"
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._process_frame)
        # The camera remains warm while VG VISTA is open.  It gives the
        # operator an immediate Start response and provides Calibration with
        # a read-only live preview without making the inspection engine run.
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(66)
        self._preview_timer.timeout.connect(self._publish_standby_preview)
        self._frame_provider = VistaFrameProvider()

        self._recipes = self._recipe_manager.list_recipes()
        self._current_recipe = ""
        self._calibration_recipe = ""
        self._running = False
        self._status_code = "READY"
        self._status_text = "Select a recipe and start inspection"
        self._confidence_percent = 0
        self._delta_x = "—"
        self._delta_y = "—"
        self._angle = "—"
        self._inspection_metrics: list[dict[str, Any]] = []
        self._baseplate_text = "Waiting for fitted glass notch"
        self._cycle_text = "READY FOR NEXT GLASS"
        self._last_saved = "No inspection has been saved in this session"
        self._last_saved_result = ""
        self._camera_message = "Camera idle"
        self._image_version = 0
        self._report_total = 0
        self._report_pass = 0
        self._report_fail = 0
        self._report_range_key = "today"
        today = date.today().isoformat()
        self._report_recipe = VistaReportsFacade.ALL_RECIPES
        self._report_custom_start = today
        self._report_custom_end = today
        self._report_snapshot: dict[str, Any] = self._empty_report_snapshot()
        self._report_message = "Ready"
        self._calibration_snapshot: dict[str, Any] = self._calibration_facade.snapshot("")
        self._calibration_preview: dict[str, Any] = {}
        self._calibration_save_result: dict[str, Any] = {}
        self._calibration_workflow_result: dict[str, Any] = {
            "succeeded": False,
            "recipe": "",
            "message": "Select a recipe to capture or finalize its golden reference.",
            "state": "",
            "errors": [],
        }
        self._recipe_creation_result: dict[str, Any] = {
            "created": False,
            "recipe": "",
            "message": "Create a staged recipe workspace before capturing its golden reference.",
            "setupRequired": True,
            "setupState": "AWAITING_GOLDEN_CAPTURE",
            "errors": [],
        }
        self._calibration_message = "Select a recipe to review its approved calibration."
        self._calibration_live_active = False
        self._calibration_view_mode = "OVERLAY"
        self._calibration_result_code = "SEARCH"
        self._calibration_status = "Waiting for live calibration diagnostics"
        self._calibration_baseplate_text = "Waiting for fitted glass notch"
        self._calibration_metrics: list[dict[str, Any]] = []
        self._calibration_saved_recipe: Optional[Recipe] = None
        self._processing_drafts: dict[str, dict[str, float]] = {}
        self._processing_show_saved = False
        self._processing_message = "Adjustments are preview-only until saved to this recipe."
        self._processing_stage = "base_closed"
        self._processing_source = "LIVE"
        self._processing_sample = None
        self._processing_output = None
        self._processing_stage_ready = False
        self._calibration_refresh_pending = False
        self._calibration_reset_pending = False
        self._offline_processing_timer = QTimer(self)
        self._offline_processing_timer.setSingleShot(True)
        self._offline_processing_timer.setInterval(self._preview_timer.interval())
        self._offline_processing_timer.timeout.connect(self._publish_standby_preview)
        self._settings_message = "Preferences are saved for this workstation."

        settings = self._settings_service.settings
        self._decision_confirmation_s = settings.decision_confirmation_seconds
        self._track_alarm_after_s = 5.0
        self._rearm_after_s = settings.clear_station_seconds
        self._confidence_scores = {"PASS": 0.0, "FAIL": 0.0, "BASEPLATE": 0.0}
        self._confidence_last_updated: Optional[float] = None
        self._report_terminal_recorded = False
        self._clear_since: Optional[float] = None
        self._baseplate_missing_since: Optional[float] = None
        self._baseplate_missing_elapsed = 0.0
        self._last_alarm_sound = 0.0

        if self._recipes:
            self._load_recipe(self._recipes[0])
            self._calibration_recipe = self._current_recipe
        else:
            self._status_code = "SETUP_REQUIRED"
            self._status_text = "No loadable recipe was found"
        self.refresh_reports()
        # Defer hardware opening until the Qt event loop is alive.  QML
        # construction and unit tests remain camera-free, while an installed
        # station begins warming the DirectShow camera during its splash.
        QTimer.singleShot(0, self._warm_camera)

    @property
    def image_provider(self) -> VistaFrameProvider:
        return self._frame_provider

    @Property(str, constant=True)
    def productName(self) -> str:  # noqa: N802 - QML-facing API
        return PRODUCT_NAME

    @Property(str, constant=True)
    def productSubtitle(self) -> str:  # noqa: N802
        return PRODUCT_SUBTITLE

    @Property(str, constant=True)
    def productVersion(self) -> str:  # noqa: N802
        return PRODUCT_VERSION

    @Property(str, constant=True)
    def releaseDate(self) -> str:  # noqa: N802
        return RELEASE_DATE

    @Property(str, constant=True)
    def authorName(self) -> str:  # noqa: N802
        return AUTHOR

    @Property("QStringList", notify=recipesChanged)
    def recipes(self) -> list[str]:
        return list(self._recipes)

    @Property(QObject, constant=True)
    def localization(self) -> QObject:
        """The shared QML language/calendar bridge for this workstation."""

        return self._localization

    @Property("QVariantMap", notify=calibrationChanged)
    def recipeCreationResult(self) -> dict[str, Any]:  # noqa: N802
        """Last audited request to create a non-production recipe workspace."""

        return dict(self._recipe_creation_result)

    @Property(str, notify=inspectionChanged)
    def currentRecipe(self) -> str:  # noqa: N802
        return self._current_recipe

    @Property(str, notify=diagnosticChanged)
    def diagnosticMessage(self) -> str:  # noqa: N802
        return self._diagnostic_message

    @Property(bool, notify=inspectionChanged)
    def running(self) -> bool:
        return self._running

    @Property(bool, notify=inspectionChanged)
    def cameraConnecting(self) -> bool:  # noqa: N802
        """Whether a background camera connection is in progress."""

        return self._camera_connecting

    @Property(bool, notify=inspectionChanged)
    def cameraReady(self) -> bool:  # noqa: N802
        """Whether the warm shared camera session can supply a live frame."""

        return self._camera_ready

    @Property(bool, notify=inspectionChanged)
    def cameraWarming(self) -> bool:  # noqa: N802
        """Whether the background shared camera session is still opening."""

        return self._camera_worker is not None and not self._camera_ready

    @Property(str, notify=inspectionChanged)
    def statusCode(self) -> str:  # noqa: N802
        return self._status_code

    @Property(str, notify=inspectionChanged)
    def statusText(self) -> str:  # noqa: N802
        return self._status_text

    @Property(int, notify=inspectionChanged)
    def confidencePercent(self) -> int:  # noqa: N802
        return self._confidence_percent

    @Property("QVariantMap", notify=inspectionChanged)
    def decisionField(self) -> dict[str, float | str]:  # noqa: N802
        """Live three-outcome confidence field for the Auto Mode decision UI.

        The returned weights are barycentric coordinates: the QML decision
        triangle places PASS at its upper vertex, FAIL at its lower-right
        vertex, and baseplate-missing at its lower-left vertex.  When the
        engine has no evidence, the dot gently returns toward the amber centre.
        """

        pass_score = float(self._confidence_scores.get("PASS", 0.0))
        fail_score = float(self._confidence_scores.get("FAIL", 0.0))
        baseplate_score = float(self._confidence_scores.get("BASEPLATE", 0.0))
        score_total = pass_score + fail_score + baseplate_score
        if score_total <= 1.0:
            # Keep uncommitted confidence as an explicit neutral share.  The
            # dot therefore travels *from* the amber centroid toward an
            # outcome vertex as evidence accumulates; it does not jump to a
            # vertex as soon as the first non-zero frame is received.
            pass_evidence = pass_score
            fail_evidence = fail_score
            baseplate_evidence = baseplate_score
            neutral_weight = 1.0 - score_total
        else:
            # Confidence scores normally remain within a unit total, but
            # normalising protects the field against a future multi-signal
            # classifier that may accumulate overlapping evidence.
            pass_evidence = pass_score / score_total
            fail_evidence = fail_score / score_total
            baseplate_evidence = baseplate_score / score_total
            neutral_weight = 0.0

        # Barycentric coordinates of the neutral centroid are one third at
        # every vertex.  Combining it with semantic evidence yields a smooth,
        # physically intuitive path through the triangle.
        pass_weight = pass_evidence + neutral_weight / 3.0
        fail_weight = fail_evidence + neutral_weight / 3.0
        baseplate_weight = baseplate_evidence + neutral_weight / 3.0
        return {
            "pass": round(pass_score * 100.0, 1),
            "fail": round(fail_score * 100.0, 1),
            "baseplate": round(baseplate_score * 100.0, 1),
            "tracking": round(neutral_weight * 100.0, 1),
            "passWeight": pass_weight,
            "failWeight": fail_weight,
            "baseplateWeight": baseplate_weight,
            "strength": min(1.0, max(pass_score, fail_score, baseplate_score)),
            "color": self._decision_field_color(
                pass_evidence,
                fail_evidence,
                baseplate_evidence,
                neutral_weight,
            ),
        }

    @Property(str, notify=inspectionChanged)
    def decisionColor(self) -> str:  # noqa: N802
        """Blended decision-field colour for the Auto Mode status ribbon."""

        return str(self.decisionField["color"])

    @Property(str, notify=inspectionChanged)
    def deltaX(self) -> str:  # noqa: N802
        return self._delta_x

    @Property(str, notify=inspectionChanged)
    def deltaY(self) -> str:  # noqa: N802
        return self._delta_y

    @Property(str, notify=inspectionChanged)
    def angle(self) -> str:
        return self._angle

    @Property("QVariantList", notify=inspectionChanged)
    def inspectionMetrics(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._inspection_metrics)

    @Property(str, notify=inspectionChanged)
    def baseplateText(self) -> str:  # noqa: N802
        return self._baseplate_text

    @Property(str, notify=inspectionChanged)
    def cycleText(self) -> str:  # noqa: N802
        return self._cycle_text

    @Property(str, notify=inspectionChanged)
    def stationPhase(self) -> str:  # noqa: N802
        """Explicit conveyor/re-arm state for the primary Auto ribbon."""

        if self._report_terminal_recorded and self._plc_service.status().awaiting_acknowledgement:
            return "PLC_ACK"
        if self._report_terminal_recorded and self._clear_since is not None:
            return "CLEARING"
        if self._report_terminal_recorded:
            return "HOLDING"
        if self._running:
            return "INSPECTING"
        return "READY"

    @Property(float, notify=inspectionChanged)
    def stationCountdownSeconds(self) -> float:  # noqa: N802
        """Remaining clear-station dwell time, or zero when not re-arming."""

        if not self._report_terminal_recorded or self._clear_since is None:
            return 0.0
        return max(0.0, self._rearm_after_s - (time.monotonic() - self._clear_since))

    @Property(str, notify=inspectionChanged)
    def stationPhaseColor(self) -> str:  # noqa: N802
        return {
            "PLC_ACK": "#20A7F5",
            "CLEARING": "#E7A52B",
            "HOLDING": "#B77A31",
            "INSPECTING": "#20A7F5",
            "READY": "#65829A",
        }.get(self.stationPhase, "#65829A")

    @Property(str, notify=inspectionChanged)
    def lastSaved(self) -> str:  # noqa: N802
        return self._last_saved

    @Property(str, notify=inspectionChanged)
    def lastSavedResult(self) -> str:  # noqa: N802
        """Stable terminal result code for the saved-result ribbon indicator."""

        return self._last_saved_result

    @Property(str, notify=inspectionChanged)
    def cameraMessage(self) -> str:  # noqa: N802
        return self._camera_message

    @Property(int, notify=imageVersionChanged)
    def imageVersion(self) -> int:  # noqa: N802
        return self._image_version

    @Property(int, notify=reportSummaryChanged)
    def reportTotal(self) -> int:  # noqa: N802
        return self._report_total

    @Property(int, notify=reportSummaryChanged)
    def reportPass(self) -> int:  # noqa: N802
        return self._report_pass

    @Property(int, notify=reportSummaryChanged)
    def reportFail(self) -> int:  # noqa: N802
        return self._report_fail

    @Property(str, notify=reportDataChanged)
    def reportRange(self) -> str:  # noqa: N802
        return self._report_range_key

    @Property(str, notify=reportDataChanged)
    def reportRangeLabel(self) -> str:  # noqa: N802
        return str(self._report_snapshot.get("range", {}).get("label", "Today"))

    @Property(str, notify=reportDataChanged)
    def reportRecipe(self) -> str:  # noqa: N802
        return self._report_recipe

    @Property("QStringList", notify=reportDataChanged)
    def reportRecipes(self) -> list[str]:  # noqa: N802
        return [str(value) for value in self._report_snapshot.get("recipes", [])]

    @Property(str, notify=reportDataChanged)
    def reportCustomStart(self) -> str:  # noqa: N802
        if self._localization.use_jalali_calendar:
            return self._localization.formatDate(self._report_custom_start)
        return self._report_custom_start

    @Property(str, notify=reportDataChanged)
    def reportCustomEnd(self) -> str:  # noqa: N802
        if self._localization.use_jalali_calendar:
            return self._localization.formatDate(self._report_custom_end)
        return self._report_custom_end

    @Property("QVariantList", notify=reportDataChanged)
    def reportTimeline(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._report_snapshot.get("timeline", []))

    @Property("QVariantList", notify=reportDataChanged)
    def reportTimelineCategories(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._report_snapshot.get("timeline_categories", []))

    @Property("QVariantList", notify=reportDataChanged)
    def reportFailureCauses(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._report_snapshot.get("failure_causes", []))

    @Property("QVariantList", notify=reportDataChanged)
    def reportFailureBreakdown(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._report_snapshot.get("failure_breakdown", []))

    @Property("QVariantList", notify=reportDataChanged)
    def reportEvents(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._report_snapshot.get("events", []))

    @Property(int, notify=reportDataChanged)
    def reportHistoryTotal(self) -> int:  # noqa: N802
        return int(self._report_snapshot.get("history_total", 0))

    @Property(bool, notify=reportDataChanged)
    def reportHistoryTruncated(self) -> bool:  # noqa: N802
        return bool(self._report_snapshot.get("history_truncated", False))

    @Property(str, notify=reportDataChanged)
    def reportMessage(self) -> str:  # noqa: N802
        return self._report_message

    @Property("QVariantMap", notify=calibrationDataChanged)
    def calibration(self) -> dict[str, Any]:
        """The currently selected recipe's read-only calibration snapshot."""

        return dict(self._calibration_snapshot)

    @Property("QVariantMap", notify=calibrationChanged)
    def calibrationTolerancePreview(self) -> dict[str, Any]:  # noqa: N802
        return dict(self._calibration_preview)

    @Property("QVariantMap", notify=calibrationChanged)
    def calibrationToleranceSaveResult(self) -> dict[str, Any]:  # noqa: N802
        """Latest audited tolerance-save result for the Calibration page."""

        return dict(self._calibration_save_result)

    @Property(str, notify=calibrationChanged)
    def calibrationRecipe(self) -> str:  # noqa: N802
        """Recipe currently being edited in Calibration, independent of Auto."""

        return self._calibration_recipe

    @Property("QVariantMap", notify=calibrationChanged)
    def calibrationWorkflowResult(self) -> dict[str, Any]:  # noqa: N802
        return dict(self._calibration_workflow_result)

    @Property(str, notify=calibrationChanged)
    def calibrationMessage(self) -> str:  # noqa: N802
        return self._calibration_message

    @Property(bool, notify=calibrationChanged)
    def calibrationLiveActive(self) -> bool:  # noqa: N802
        return self._calibration_live_active

    @Property(str, notify=calibrationChanged)
    def calibrationViewMode(self) -> str:  # noqa: N802
        return self._calibration_view_mode

    @Property(str, notify=calibrationChanged)
    def calibrationResultCode(self) -> str:  # noqa: N802
        return self._calibration_result_code

    @Property(str, notify=calibrationChanged)
    def calibrationStatus(self) -> str:  # noqa: N802
        return self._calibration_status

    @Property(str, notify=calibrationChanged)
    def calibrationBaseplateText(self) -> str:  # noqa: N802
        return self._calibration_baseplate_text

    @Property("QVariantList", notify=calibrationChanged)
    def calibrationMetrics(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._calibration_metrics)

    @Property("QVariantList", notify=processingControlsChanged)
    def calibrationProcessingControls(self) -> list[dict[str, Any]]:  # noqa: N802
        recipe = self._calibration_saved_recipe
        if recipe is None:
            return []
        groups = control_groups(recipe.cfg)
        saved = {control.key: control.value(recipe.cfg) for _, controls in groups for control in controls}
        return [{"title": group, "controls": [
            {"key": control.key, "title": control.title, "min": min(control.minimum, saved[control.key]),
             "max": max(control.maximum, saved[control.key]), "step": control.step,
             "guide": control.guide, "unit": control.unit,
             "saved": saved[control.key],
             "companionSaved": saved.get(control.key.replace("canny_high", "canny_low")
                                         if control.key.endswith("canny_high")
                                         else control.key.replace("canny_low", "canny_high"))}
            for control in controls
        ]} for group, controls in groups]

    @Property("QVariantList", notify=processingControlsChanged)
    def calibrationProcessingStages(self) -> list[dict[str, str]]:  # noqa: N802
        recipe = self._calibration_saved_recipe
        return process_stages(recipe.cfg) if recipe is not None else []

    @Property("QVariantMap", notify=processingControlsChanged)
    def calibrationProcessingRecipe(self) -> dict[str, Any]:  # noqa: N802
        recipe = self._calibration_saved_recipe
        return {"hasGolden": bool(recipe and recipe.golden_image_path)}

    @Property("QVariantMap", notify=processingChanged)
    def calibrationProcessing(self) -> dict[str, Any]:  # noqa: N802
        return {
            "draft": dict(self._processing_draft()),
            "showSaved": self._processing_show_saved,
            "message": self._processing_message,
            "source": self._processing_source,
            "stage": self._processing_stage,
            "stageReady": self._processing_stage_ready,
            "hasFrame": self._processing_output is not None,
        }

    @Property(str, notify=calibrationChanged)
    def calibrationProcessingEvidence(self) -> str:  # noqa: N802
        out = self._processing_output
        if out is None:
            return ""
        stab = out.stab_info or {}
        base = out.detector_dbg or {}
        notch = stab.get("current_dark_debug") or stab.get("legacy_lines_debug") or {}
        translate = self._localization.tr
        parts = []
        if notch:
            if stab.get("measurement_datum_valid"):
                parts.append(translate("Notch fit available"))
            else:
                reason = notch.get("reason") if not notch.get("ok") else stab.get("reason")
                parts.append(translate("No valid notch datum") + (": " + reason.replace("_", " ") if reason and reason != "ok" else ""))
        if stab.get("baseplate_fresh"):
            parts.append(translate("Baseplate detected"))
            if base.get("stage") == "padded_full":
                parts.append(translate("Expanded search window"))
        elif base:
            parts.append(translate("No current baseplate") + ": " + str(base.get("reason", "not found")).replace("_", " "))
            rejected = base.get("rejection_counts") or {}
            if rejected:
                reason = max(rejected, key=rejected.get)
                parts.append(translate("Most common rejection") + f": {reason.replace('_', ' ')} ({rejected[reason]})")
        return " · ".join(parts)

    @Property("QVariantMap", notify=settingsChanged)
    def workstationSettings(self) -> dict[str, Any]:  # noqa: N802
        return self._settings_service.as_mapping()

    @Property(str, notify=settingsChanged)
    def settingsMessage(self) -> str:  # noqa: N802
        return self._settings_message

    @Property(str, notify=settingsChanged)
    def settingsPath(self) -> str:  # noqa: N802
        return str(self._settings_service.path)

    @Property(str, notify=settingsChanged)
    def interfaceLanguage(self) -> str:  # noqa: N802
        return self._settings_service.settings.language

    @Property(bool, notify=settingsChanged)
    def useJalaliCalendar(self) -> bool:  # noqa: N802
        return self._settings_service.settings.use_jalali_calendar

    @Property(bool, notify=settingsChanged)
    def alarmSoundEnabled(self) -> bool:  # noqa: N802
        return self._settings_service.settings.alarm_sound_enabled

    @Property(bool, notify=settingsChanged)
    def reduceAlarmFlashing(self) -> bool:  # noqa: N802
        return self._settings_service.settings.reduce_alarm_flashing

    @Property(float, notify=settingsChanged)
    def decisionConfirmationSeconds(self) -> float:  # noqa: N802
        return self._settings_service.settings.decision_confirmation_seconds

    @Property(float, notify=settingsChanged)
    def clearStationSeconds(self) -> float:  # noqa: N802
        return self._settings_service.settings.clear_station_seconds

    @Property(int, notify=settingsChanged)
    def controlSizePercent(self) -> int:  # noqa: N802
        return self._settings_service.settings.control_size_percent

    @Property("QStringList", notify=settingsChanged)
    def navigationOrder(self) -> list[str]:  # noqa: N802
        return list(self._settings_service.settings.navigation_order)

    @Property(bool, notify=manualTestChanged)
    def manualTestBusy(self) -> bool:  # noqa: N802
        return self._manual_busy

    @Property(str, notify=manualTestChanged)
    def manualTestStatus(self) -> str:  # noqa: N802
        return self._manual_status

    @Property(str, notify=manualTestChanged)
    def manualTestResultCode(self) -> str:  # noqa: N802
        return self._manual_result_code

    @Property(str, notify=manualTestChanged)
    def manualTestViewMode(self) -> str:  # noqa: N802
        return self._manual_view_mode

    @Property("QVariantList", notify=manualTestChanged)
    def manualTestMetrics(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._manual_metrics)

    @Property(bool, notify=manualTestChanged)
    def manualTestAvailable(self) -> bool:  # noqa: N802
        return bool(
            self._engine.recipe is not None
            and not self._running
            and not self._camera_connecting
            and not self._manual_busy
            and self._manual_capture_worker is None
            and (self._camera_worker is None or self._camera_ready)
        )

    @Property(str, notify=inspectionChanged)
    def plcSummary(self) -> str:  # noqa: N802
        status = self._plc_service.status()
        if status.connection_state == 0:
            return "PLC handoff staged · configuration locked until commissioning"
        if status.awaiting_acknowledgement:
            return f"PLC acknowledgement pending · sequence {status.pending_sequence}"
        return status.connection_state.name.replace("_", " ")

    @Property(str, constant=True)
    def databasePath(self) -> str:  # noqa: N802
        return str(self._report_store.db_path)

    @Slot(str)
    def selectRecipe(self, recipe_name: str) -> None:  # noqa: N802
        if (
            self._running
            or self._camera_connecting
            or self._manual_busy
            or not recipe_name
            or recipe_name == self._current_recipe
        ):
            return
        setup_status = self._recipe_creation_service.setup_status(recipe_name)
        if setup_status.setup_required:
            # A staged workspace intentionally has no golden image.  Do not
            # clear a valid active recipe merely because an operator browsed
            # the selector; Auto Mode must remain safe until setup is complete.
            self._status_code = "SETUP_REQUIRED"
            self._status_text = f"{setup_status.recipe} is awaiting golden capture"
            self._calibration_message = setup_status.message
            self.inspectionChanged.emit()
            self.calibrationChanged.emit()
            return
        self._load_recipe(str(recipe_name))

    @Slot(str)
    def createRecipe(self, recipe_name: str) -> None:  # noqa: N802
        """Create an empty, explicitly non-production recipe workspace.

        A new recipe never inherits a golden image or tolerance from the
        selected product.  This makes the creation affordance safe to expose
        in the operator-facing Calibration workspace.
        """

        if self._running or self._camera_connecting or self._manual_busy:
            self._recipe_creation_result = {
                "created": False,
                "recipe": str(recipe_name or "").strip(),
                "message": "Stop active camera work before creating a recipe workspace.",
                "setupRequired": True,
                "setupState": "AWAITING_GOLDEN_CAPTURE",
                "errors": [],
            }
            self.calibrationChanged.emit()
            return

        result = self._recipe_creation_service.create(recipe_name)
        self._recipe_creation_result = result.as_dict()
        if result.created:
            self._recipes = self._recipe_manager.list_recipes()
            self._calibration_recipe = result.recipe
            self._calibration_message = result.message
            self.recipesChanged.emit()
            self._configure_calibration_engine()
            self._refresh_calibration_snapshot()
            return
        self.calibrationChanged.emit()

    @Slot(str)
    def openCalibrationRecipe(self, recipe_name: str) -> None:  # noqa: N802
        """Choose a recipe for setup without interrupting the Auto recipe."""

        name = str(recipe_name or "").strip()
        if self._running or self._camera_connecting or self._manual_busy or name not in self._recipes:
            return
        self._calibration_recipe = name
        self._calibration_save_result = {}
        self._calibration_workflow_result = {
            "succeeded": False,
            "recipe": name,
            "message": "Recipe selected for calibration.",
            "state": "",
            "errors": [],
        }
        self._configure_calibration_engine()
        self._refresh_calibration_snapshot()

    @Slot()
    def captureGoldenReference(self) -> None:  # noqa: N802
        """Capture live notch/baseplate geometry into the calibration recipe."""

        target = self._calibration_recipe or self._current_recipe
        if self._running or self._camera_connecting or self._manual_busy:
            self._set_calibration_workflow_failure(target, "Stop Auto Mode before capturing a golden reference.")
            return
        if not target:
            self._set_calibration_workflow_failure("", "Select a recipe before capturing a golden reference.")
            return
        calibration_recipe = self._calibration_saved_recipe
        if self._processing_draft():
            self._set_calibration_workflow_failure(target, "Save or discard the image adjustments before capturing a golden reference.")
            return
        if calibration_recipe is None:
            self._set_calibration_workflow_failure(target, "Load the selected recipe's setup diagnostics before capturing.")
            return
        frame = None
        if self._camera_worker is not None and self._camera_ready:
            _sequence, frame = self._camera_worker.take_latest_frame()
        if frame is None:
            self._set_calibration_workflow_failure(target, "The shared camera is not ready. Wait for the live preview, then try again.")
            return
        try:
            capture_engine = QCPreviewEngine()
            capture_engine.set_recipe(deepcopy(calibration_recipe))
            capture_engine.settings.stable_need = 1
            capture_engine.settings.stab_every_n = 1
            output = capture_engine.process_frame(frame)
        except Exception as exc:
            self._set_calibration_workflow_failure(target, f"Golden capture processing failed: {exc}")
            return
        result = self._recipe_lifecycle_service.capture_golden(
            target,
            frame,
            output,
            calibration_recipe.cfg,
        )
        self._calibration_workflow_result = result.as_dict()
        result_message = result.message if result.succeeded else "; ".join(result.errors) or result.message
        if result.succeeded:
            self._configure_calibration_engine()
        self._refresh_calibration_snapshot()
        # Refresh the facts without hiding immediate capture feedback.
        self._calibration_message = result_message
        self.calibrationChanged.emit()

    @Slot()
    def finalizeCalibrationRecipe(self) -> None:  # noqa: N802
        """Enable a captured recipe only after its configuration is complete."""

        target = self._calibration_recipe or self._current_recipe
        if self._running or self._camera_connecting or self._manual_busy:
            self._set_calibration_workflow_failure(target, "Stop Auto Mode before finalizing a recipe.")
            return
        result = self._recipe_lifecycle_service.finalize(target)
        self._calibration_workflow_result = result.as_dict()
        self._calibration_message = result.message if result.succeeded else "; ".join(result.errors) or result.message
        if result.succeeded and target == self._current_recipe:
            self._load_recipe(target)
        else:
            if result.succeeded:
                self._configure_calibration_engine()
            self._refresh_calibration_snapshot()

    @Slot()
    def removeCalibrationRecipe(self) -> None:  # noqa: N802
        """Archive the calibration recipe after QML's explicit confirmation."""

        target = self._calibration_recipe
        if self._running or self._camera_connecting or self._manual_busy:
            self._set_calibration_workflow_failure(target, "Stop Auto Mode before removing a recipe.")
            return
        if not target:
            self._set_calibration_workflow_failure("", "Select a recipe before removing it.")
            return
        if target == self._current_recipe:
            self._set_calibration_workflow_failure(target, "Choose another active recipe before removing this one.")
            return
        result = self._recipe_lifecycle_service.retire(target)
        self._calibration_workflow_result = result.as_dict()
        self._calibration_message = result.message if result.succeeded else "; ".join(result.errors) or result.message
        if result.succeeded:
            if self._calibration_saved_recipe is not None:
                self._processing_drafts.pop(self._calibration_saved_recipe.config_path, None)
            self._recipes = self._recipe_manager.list_recipes()
            self._calibration_recipe = self._current_recipe
            self.recipesChanged.emit()
            self._configure_calibration_engine()
        self._refresh_calibration_snapshot()

    @Slot()
    def startInspection(self) -> None:  # noqa: N802
        if self._running or self._camera_connecting:
            return
        if self._manual_busy or self._manual_capture_worker is not None:
            self._status_code = "READY"
            self._status_text = "Manual diagnostic capture is using the camera"
            self._camera_message = "Wait for the one-shot diagnostic test to finish"
            self.inspectionChanged.emit()
            self.manualTestChanged.emit()
            return
        if self._engine.recipe is None:
            self._status_code = "SETUP_REQUIRED"
            self._status_text = "Load a valid recipe before starting"
            self.inspectionChanged.emit()
            return
        setup_status = self._recipe_creation_service.setup_status(self._current_recipe)
        if setup_status.setup_required:
            self._status_code = "SETUP_REQUIRED"
            self._status_text = f"{setup_status.recipe} needs golden capture and finalization"
            self.inspectionChanged.emit()
            return
        if self._camera_worker is not None and self._camera_ready:
            self._begin_inspection()
            return
        if self._camera_worker is not None:
            self._status_code = "CAMERA_CONNECTING"
            self._status_text = "Warming camera · Auto Mode will start when live"
            self._camera_message = "Preparing the shared camera stream"
            self._camera_connecting = True
            self._camera_start_requested = True
            self.inspectionChanged.emit()
            self.manualTestChanged.emit()
            return

        self._camera_connecting = True
        self._camera_start_requested = True
        self._status_code = "CAMERA_CONNECTING"
        self._status_text = "Connecting to camera · Auto Mode will start when live"
        self._cycle_text = "CAMERA STARTUP · PLEASE WAIT"
        self._camera_message = "Opening camera in background"
        self.inspectionChanged.emit()
        self.manualTestChanged.emit()
        self._start_camera_worker()

    @Slot()
    def stopInspection(self) -> None:  # noqa: N802
        if (
            not self._running
            and self._camera_worker is None
            and not self._camera_connecting
            and not self._camera_start_requested
        ):
            return
        self._running = False
        self._camera_start_requested = False
        self._camera_connecting = False
        self._timer.stop()
        self._status_code = "READY"
        self._status_text = "Inspection stopped"
        self._cycle_text = "READY FOR NEXT GLASS"
        self._camera_message = "Camera warm · live preview ready" if self._camera_ready else "Camera idle"
        self.inspectionChanged.emit()
        self.manualTestChanged.emit()

    @Slot()
    def enterCalibrationMode(self) -> None:  # noqa: N802
        """Run live, non-recording diagnostics while Calibration is visible."""

        auto_was_active = self._running or self._camera_connecting or self._camera_start_requested
        if auto_was_active:
            self.stopInspection()
        self._calibration_live_active = True
        self._last_preview_frame_sequence = 0
        self._configure_calibration_engine()
        self._status_code = "READY"
        self._status_text = "Auto inspection paused for calibration"
        self._cycle_text = "CALIBRATION MODE · LIVE CAMERA RETAINED"
        self._camera_message = (
            "Camera warm · live calibration preview ready"
            if self._camera_ready
            else "Preparing camera for calibration preview"
        )
        self._calibration_message = (
            "Auto Mode paused automatically. Live inspection diagnostics are active "
            "without saving reports or sending PLC results."
        )
        self._calibration_workflow_result = {
            "succeeded": True,
            "recipe": self._calibration_recipe or self._current_recipe,
            "message": self._calibration_message,
            "state": "CALIBRATION_READY",
            "errors": [],
        }
        self.inspectionChanged.emit()
        self.calibrationChanged.emit()

    @Slot()
    def leaveCalibrationMode(self) -> None:  # noqa: N802
        """Stop setup processing when the operator leaves Calibration."""

        if not self._calibration_live_active:
            return
        self._calibration_live_active = False
        self._reset_processing_source()
        self._offline_processing_timer.stop()
        self.processingChanged.emit()
        self._calibration_result_code = "SEARCH"
        self._calibration_status = "Calibration diagnostics paused"
        self._calibration_baseplate_text = "Waiting for fitted glass notch"
        self._calibration_metrics = []
        self.calibrationChanged.emit()

    @Slot(str)
    def setCalibrationViewMode(self, mode: str) -> None:  # noqa: N802
        selected = str(mode or "OVERLAY").strip().upper()
        if selected not in {"OVERLAY", "PROC", "RAW"} or selected == self._calibration_view_mode:
            return
        self._calibration_view_mode = selected
        self._reset_processing_source()
        self._schedule_calibration_refresh(reset_engine=True, invalidate=True)
        self.processingChanged.emit()
        self.calibrationChanged.emit()

    @Slot(str)
    def setCalibrationProcessingStage(self, stage: str) -> None:  # noqa: N802
        if stage == self._processing_stage or not any(item["key"] == stage for item in self.calibrationProcessingStages):
            return
        self._processing_stage = stage
        if self._calibration_view_mode == "PROC":
            self._display_processing_stage()
        self.processingChanged.emit()

    @Slot(str)
    def setCalibrationProcessingSource(self, source: str) -> None:  # noqa: N802
        recipe = self._calibration_saved_recipe
        if self._calibration_view_mode != "PROC" or recipe is None or source == self._processing_source:
            return
        if source == "GOLDEN" and recipe.golden_image_path:
            sample = recipe.golden_bgr
        elif source == "FROZEN" and self._camera_ready and self._camera_worker is not None:
            _, frame = self._camera_worker.take_latest_frame()
            if frame is None:
                return
            sample = frame.copy()
        elif source == "LIVE":
            sample = None
        else:
            return
        self._processing_source = source
        self._processing_sample = sample
        self._processing_output = None
        self._processing_stage_ready = False
        self._processing_show_saved = False
        self._schedule_calibration_refresh(reset_engine=True, invalidate=True)
        self.processingChanged.emit()

    @Slot(bool)
    def showSavedCalibrationProcessing(self, show_saved: bool) -> None:  # noqa: N802
        if self._processing_sample is None or not self._processing_draft() or self._processing_show_saved == show_saved:
            return
        self._processing_show_saved = show_saved
        self._schedule_calibration_refresh(reset_engine=True, invalidate=True)
        self.processingChanged.emit()

    @Slot(str, float)
    def setCalibrationProcessingValue(self, key: str, value: float) -> None:  # noqa: N802
        recipe = self._calibration_saved_recipe
        if recipe is None or not self._calibration_live_active or self._running or self._manual_busy:
            return
        controls = {control.key: control for _, group in control_groups(recipe.cfg) for control in group}
        if key not in controls:
            return
        control = controls[key]
        draft = self._processing_draft()
        try:
            adjusted = control.adjusted(value)
            if "canny_" in key:
                prefix = "rectangular_" if key.startswith("rectangular_") else ""
                low_key, high_key = prefix + "canny_low", prefix + "canny_high"
                candidate = {**recipe.cfg, **draft, key: adjusted}
                if controls[low_key].value(candidate) >= controls[high_key].value(candidate):
                    raise ValueError("The edge linking threshold must be lower than the strong-edge threshold.")
        except ValueError as exc:
            self._processing_message = str(exc)
            self.processingChanged.emit()
            return
        if adjusted == control.value(recipe.cfg):
            draft.pop(key, None)
        else:
            draft[key] = adjusted
        stage_changed = control.stage != self._processing_stage
        self._processing_show_saved = False
        self._processing_stage = control.stage
        if stage_changed:
            self._processing_stage_ready = False
        if self._calibration_view_mode != "PROC":
            self.setCalibrationViewMode("PROC")
        self._processing_message = "Unsaved adjustments · preview only" if draft else "Using saved processing settings."
        self._schedule_calibration_refresh(reset_engine=True)
        self.processingChanged.emit()

    @Slot()
    def discardCalibrationProcessing(self) -> None:  # noqa: N802
        self._processing_draft().clear()
        self._processing_show_saved = False
        self._processing_message = "Using saved processing settings."
        self._schedule_calibration_refresh(reset_engine=True, invalidate=True)
        self.processingChanged.emit()

    @Slot()
    def saveCalibrationProcessing(self) -> None:  # noqa: N802
        recipe = self._calibration_saved_recipe
        draft = self._processing_draft()
        if recipe is None or not draft or self._running or self._camera_connecting or self._manual_busy:
            return
        try:
            config = self._recipe_lifecycle_service.save_processing(recipe, draft)
        except (OSError, ValueError) as exc:
            self._processing_message = f"Processing settings were not saved: {exc}"
            self.processingChanged.emit()
            return
        if not recipe.golden_image_path:
            # Keep the staged detector defaults in memory, not in unrelated on-disk fields.
            config = {**recipe.cfg, **config}
        self._calibration_saved_recipe = replace(recipe, cfg=config)
        self._apply_calibration_engine_recipe()
        draft.clear()
        if self._engine.recipe is not None and self._engine.recipe.config_path == recipe.config_path:
            self._engine.set_recipe(replace(self._engine.recipe, cfg=deepcopy(config)))
        self._processing_show_saved = False
        self._processing_message = "Processing settings saved to this recipe."
        self._schedule_calibration_refresh(reset_engine=True, invalidate=True)
        self.processingControlsChanged.emit()
        self.processingChanged.emit()

    @Slot()
    def refreshReports(self) -> None:  # noqa: N802
        self.refresh_reports()

    @Slot(str)
    def setReportRange(self, range_key: str) -> None:  # noqa: N802
        """Select a named report range without fabricating a date filter."""

        previous = self._report_range_key
        self._report_range_key = str(range_key or "today")
        try:
            self.refresh_reports()
        except ValueError as exc:
            self._report_range_key = previous
            self._report_message = str(exc)
            self.reportDataChanged.emit()

    @Slot(str)
    def setReportRecipe(self, recipe_name: str) -> None:  # noqa: N802
        self._report_recipe = str(recipe_name or VistaReportsFacade.ALL_RECIPES)
        self.refresh_reports()

    @Slot(str, str)
    def setReportCustomRange(self, start_date: str, end_date: str) -> None:  # noqa: N802
        """Apply an inclusive displayed-date range without altering SQLite data."""

        previous_start = self._report_custom_start
        previous_end = self._report_custom_end
        previous_range = self._report_range_key
        try:
            if self._localization.use_jalali_calendar:
                start_presentation = self._localization.jalali_input_presentation(start_date)
                end_presentation = self._localization.jalali_input_presentation(end_date)
                if not start_presentation.get("valid"):
                    raise ValueError(str(start_presentation.get("error") or "Enter a valid Solar Hijri start date."))
                if not end_presentation.get("valid"):
                    raise ValueError(str(end_presentation.get("error") or "Enter a valid Solar Hijri end date."))
                self._report_custom_start = str(start_presentation["gregorianIso"])
                self._report_custom_end = str(end_presentation["gregorianIso"])
            else:
                self._report_custom_start = str(start_date or "").strip()
                self._report_custom_end = str(end_date or "").strip()
        except ValueError as exc:
            self._report_custom_start = previous_start
            self._report_custom_end = previous_end
            self._report_range_key = previous_range
            self._report_message = str(exc)
            self.reportDataChanged.emit()
            return
        self._report_range_key = "custom"
        try:
            self.refresh_reports()
        except ValueError as exc:
            self._report_custom_start = previous_start
            self._report_custom_end = previous_end
            self._report_range_key = previous_range
            self._report_message = str(exc)
            self.reportDataChanged.emit()

    @Slot(float, float, float)
    def previewCalibrationTolerances(self, x_mm: float, y_mm: float, angle_deg: float) -> None:  # noqa: N802
        """Validate a candidate mm/mm/deg limit set without modifying a recipe."""

        try:
            self._calibration_preview = self._calibration_facade.preview_tolerances(
                self._calibration_recipe or self._current_recipe,
                x_mm,
                y_mm,
                angle_deg,
            )
            self._calibration_message = str(
                self._calibration_preview.get("message")
                or "Tolerance preview updated. No production recipe has changed."
            )
        except Exception as exc:
            self._calibration_preview = {}
            self._calibration_message = f"Tolerance preview unavailable: {exc}"
        self.calibrationChanged.emit()

    @Slot(float, float, float)
    def saveCalibrationTolerances(self, x_mm: float, y_mm: float, angle_deg: float) -> None:  # noqa: N802
        """Persist operator-entered physical tolerances after QML confirmation.

        This is intentionally the only QML-facing recipe write.  It is
        blocked while Auto Mode owns the camera, atomically updates only the
        physical limits and their pixel cache, and leaves a recoverable audit
        record outside the installed application directory.
        """

        # A background preview session owns no inspection state and is kept
        # warm deliberately for responsiveness.  Only an active Auto cycle,
        # connection transition, or diagnostic measurement makes a recipe
        # write unsafe.
        if self._running or self._camera_connecting or self._manual_busy:
            self._calibration_save_result = {
                "saved": False,
                "message": "Stop active inspection or the diagnostic test before changing recipe tolerances.",
                "errors": ["Auto Mode or a diagnostic measurement is active"],
            }
            self._calibration_message = str(self._calibration_save_result["message"])
            self.calibrationChanged.emit()
            return
        target_recipe = self._calibration_recipe or self._current_recipe
        if not target_recipe:
            self._calibration_save_result = {
                "saved": False,
                "message": "Select a valid recipe before changing tolerances.",
                "errors": ["No recipe selected"],
            }
            self._calibration_message = str(self._calibration_save_result["message"])
            self.calibrationChanged.emit()
            return

        result = self._calibration_writer.save_tolerances(
            target_recipe,
            x_mm=x_mm,
            y_mm=y_mm,
            angle_deg=angle_deg,
        )
        self._calibration_save_result = result.as_dict()
        self._calibration_message = str(result.message)
        if result.saved and result.recipe == self._current_recipe:
            # Reload through RecipeManager so the live inspection engine reads
            # the exact same saved limits and px conversion shown in QML.
            self._load_recipe(result.recipe)
            self._calibration_message = str(result.message)
        elif result.saved:
            self._refresh_calibration_snapshot()
            self._calibration_message = str(result.message)
        self.calibrationChanged.emit()

    @Slot(str)
    def setInterfaceLanguage(self, language: str) -> None:  # noqa: N802
        self._update_settings(language=language)

    @Slot(bool)
    def setUseJalaliCalendar(self, enabled: bool) -> None:  # noqa: N802
        self._update_settings(use_jalali_calendar=bool(enabled))

    @Slot(bool)
    def setAlarmSoundEnabled(self, enabled: bool) -> None:  # noqa: N802
        self._update_settings(alarm_sound_enabled=bool(enabled))

    @Slot(bool)
    def setReduceAlarmFlashing(self, enabled: bool) -> None:  # noqa: N802
        self._update_settings(reduce_alarm_flashing=bool(enabled))

    @Slot(float)
    def setDecisionConfirmationSeconds(self, seconds: float) -> None:  # noqa: N802
        self._update_settings(decision_confirmation_seconds=float(seconds))

    @Slot(float)
    def setClearStationSeconds(self, seconds: float) -> None:  # noqa: N802
        self._update_settings(clear_station_seconds=float(seconds))

    @Slot(int)
    def setControlSizePercent(self, percent: int) -> None:  # noqa: N802
        self._update_settings(control_size_percent=int(percent))

    @Slot(str, int)
    def moveNavigationItem(self, key: str, offset: int) -> None:  # noqa: N802
        try:
            self._settings_service.move_navigation_item(str(key), int(offset))
        except (ValueError, VistaSettingsPersistenceError) as exc:
            self._settings_message = f"Navigation order was not saved: {exc}"
            self.settingsChanged.emit()

    @Slot()
    def restoreDefaultSettings(self) -> None:  # noqa: N802
        try:
            self._settings_service.restore_defaults()
        except VistaSettingsPersistenceError as exc:
            self._settings_message = f"Defaults were not restored: {exc}"
            self.settingsChanged.emit()

    @Slot(result=str)
    def saveDiagnosticFrame(self) -> str:  # noqa: N802
        """Export a copy from the existing stream without recording an inspection."""

        if self._camera_worker is None or not self._camera_ready:
            self._diagnostic_message = "Frame not saved: the shared camera is not ready."
            self.diagnosticChanged.emit()
            return ""

        written_paths: list[Path] = []
        try:
            sequence, latest = self._camera_worker.take_latest_frame()
            if latest is None or getattr(latest, "size", 0) == 0:
                self._diagnostic_message = "Frame not saved: no live camera frame is available yet."
                self.diagnosticChanged.emit()
                return ""
            # Never annotate, resize or hand the shared camera buffer to an
            # encoder: other consumers continue using the same live stream.
            frame = latest.copy()
            height, width = frame.shape[:2]
            exported_at = datetime.now(timezone.utc)
            encoded_ok, encoded = cv2.imencode(".png", frame)
            if not encoded_ok:
                raise ValueError("the raw camera frame could not be encoded as PNG")

            directory = self._repo_root / "output" / "diagnostics"
            directory.mkdir(parents=True, exist_ok=True)
            stem = f"raw_{exported_at:%Y%m%dT%H%M%S_%fZ}_{int(sequence)}_{uuid4().hex[:8]}"
            image_path = directory / f"{stem}.png"
            metadata_path = directory / f"{stem}.json"
            metadata = {
                "exported_at_utc": exported_at.isoformat(),
                "frame_sequence": int(sequence),
                "width": int(width),
                "height": int(height),
                "auto_recipe": self._current_recipe,
                "calibration_recipe": self._calibration_recipe,
            }
            # Exclusive writes protect previous evidence even if a filename
            # collision occurs. Remove only files created by this request on
            # failure, so an incomplete export is never presented as success.
            with image_path.open("xb") as stream:
                written_paths.append(image_path)
                stream.write(encoded.tobytes())
            with metadata_path.open("x", encoding="utf-8") as stream:
                written_paths.append(metadata_path)
                json.dump(metadata, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except (OSError, ValueError, TypeError, AttributeError, cv2.error) as exc:
            for path in written_paths:
                try:
                    path.unlink()
                except OSError:
                    pass
            self._diagnostic_message = f"Frame not saved: {exc}"
            self.diagnosticChanged.emit()
            return ""

        self._diagnostic_message = f"Raw frame saved: {image_path}"
        self.diagnosticChanged.emit()
        return str(image_path)

    @Slot(str)
    def runManualTest(self, view_mode: str = "OVERLAY") -> None:  # noqa: N802
        """Run one clearly labelled diagnostic inspection without recording it."""

        requested_mode = str(view_mode or "OVERLAY").upper()
        if requested_mode not in {"RAW", "PROC", "OVERLAY"}:
            requested_mode = "OVERLAY"
        self._manual_view_mode = requested_mode

        if self._manual_busy or self._manual_capture_worker is not None:
            self._manual_status = "Diagnostic capture already in progress"
            self.manualTestChanged.emit()
            return
        if self._running or self._camera_connecting:
            self._manual_status = "Stop Auto Mode before using the diagnostic camera"
            self._manual_result_code = "BLOCKED"
            self.manualTestChanged.emit()
            return
        if self._engine.recipe is None:
            self._manual_status = "Load a valid recipe before running a diagnostic test"
            self._manual_result_code = "SETUP_REQUIRED"
            self.manualTestChanged.emit()
            return

        self._manual_busy = True
        self._manual_result_code = "CAPTURING"
        self._manual_metrics = []
        # Reuse the pre-warmed shared stream when it is available.  This
        # avoids opening a second DirectShow session and makes a one-shot
        # technician diagnostic feel immediate.
        if self._camera_worker is not None and self._camera_ready:
            _sequence, frame = self._camera_worker.take_latest_frame()
            if frame is None:
                self._manual_busy = False
                self._manual_result_code = "CAMERA_WARMING"
                self._manual_status = "The camera is warm but no frame is available yet"
                self.manualTestChanged.emit()
                return
            self._manual_status = "Measuring one frame from the shared live camera"
            QTimer.singleShot(0, lambda captured_frame=frame.copy(): self._on_manual_frame_captured(None, captured_frame))
            self.manualTestChanged.emit()
            return
        if self._camera_worker is not None:
            # The shared camera is already opening.  Starting a second
            # DirectShow session here would make both the diagnostic tool and
            # Auto Mode less reliable, so wait for the warm stream instead.
            self._manual_busy = False
            self._manual_result_code = "CAMERA_WARMING"
            self._manual_status = "Camera is warming; try the diagnostic test again when live preview appears"
            self.manualTestChanged.emit()
            return

        self._manual_status = "Opening camera for one diagnostic frame"
        worker = VistaManualCaptureWorker(self)
        self._manual_capture_worker = worker
        worker.captured.connect(
            lambda frame, active_worker=worker: self._on_manual_frame_captured(active_worker, frame),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            lambda message, active_worker=worker: self._on_manual_capture_failed(active_worker, message),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.finished.connect(
            lambda active_worker=worker: self._on_manual_capture_finished(active_worker),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.start()
        self.manualTestChanged.emit()

    @Slot()
    def shutdown(self) -> None:
        self._shutting_down = True
        self.stopInspection()
        self._preview_timer.stop()
        self._offline_processing_timer.stop()
        self._processing_executor.shutdown(wait=True, cancel_futures=True)
        worker = self._camera_worker
        if worker is not None and worker.isRunning():
            worker.stop()
            worker.wait(1500)
        manual_worker = self._manual_capture_worker
        if manual_worker is not None and manual_worker.isRunning():
            manual_worker.stop()
            manual_worker.wait(1500)
        self._plc_service.stop()

    def refresh_reports(self) -> None:
        week_start = 5 if self._settings_service.settings.use_jalali_calendar else 0
        snapshot = self._reports_facade.snapshot(
            self._report_range_key,
            recipe=self._report_recipe,
            custom_start=self._report_custom_start,
            custom_end=self._report_custom_end,
            week_start=week_start,
            calendar_system="jalali" if self._settings_service.settings.use_jalali_calendar else "gregorian",
            configured_recipes=self._recipes,
        )
        self._report_snapshot = self._localized_report_snapshot(snapshot)
        self._report_range_key = str(snapshot["range"]["key"])
        self._report_recipe = str(snapshot["recipe"])
        summary = snapshot["summary"]
        self._report_total = int(summary["total"])
        self._report_pass = int(summary["pass"])
        self._report_fail = int(summary["fail"])
        self._report_message = "Updated from the local durable inspection record."
        self.reportSummaryChanged.emit()
        self.reportDataChanged.emit()

    def _localized_report_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        """Decorate report text for the selected locale without touching data.

        The source facade remains a stable, Gregorian query model.  This thin
        display layer changes only labels and timestamp text handed to QML, so
        report exports and SQLite records retain their original ISO values.
        """

        localized = deepcopy(snapshot)
        report_range = localized.get("range")
        if not isinstance(report_range, dict):
            return localized

        range_key = str(report_range.get("key") or "today")
        start_source = str(report_range.get("start") or "")
        end_source = str(report_range.get("end") or "")
        try:
            inclusive_end_source = (datetime.fromisoformat(end_source) - timedelta(days=1)).isoformat()
        except ValueError:
            inclusive_end_source = end_source

        translate = self._localization.tr
        display_date = self._localization.formatDate
        if range_key == "today":
            report_range["label"] = f"{translate('Today')} · {display_date(start_source, True)}"
        elif range_key == "week":
            if self._localization.use_jalali_calendar:
                report_range["label"] = str(self._localization.weekPresentation(start_source).get("label") or "")
            else:
                report_range["label"] = (
                    f"{translate('Week')} · {display_date(start_source)} – {display_date(inclusive_end_source)}"
                )
        elif range_key == "month":
            report_range["label"] = self._localization.formatMonth(start_source)
        elif range_key == "year":
            report_range["label"] = display_date(start_source).split("/")[0]
        elif range_key == "custom":
            report_range["label"] = (
                f"{translate('Custom')} · {display_date(start_source)} – {display_date(inclusive_end_source)}"
            )

        for key in ("timeline_categories", "failure_causes", "failure_breakdown"):
            rows = localized.get(key)
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and row.get("label") is not None:
                    row["label"] = translate(row["label"])

        granularity = str(report_range.get("granularity") or "")
        timeline_rows = localized.get("timeline")
        if isinstance(timeline_rows, list):
            for row in timeline_rows:
                if not isinstance(row, dict):
                    continue
                source = str(row.get("start") or "")
                if granularity == "hour":
                    try:
                        label = datetime.fromisoformat(source).strftime("%H:%M")
                    except ValueError:
                        label = str(row.get("label") or "")
                    row["label"] = self._localization.digits(label)
                elif granularity == "month":
                    row["label"] = self._localization.formatMonth(source)
                else:
                    row["label"] = display_date(source)

        event_rows = localized.get("events")
        if isinstance(event_rows, list):
            for row in event_rows:
                if not isinstance(row, dict):
                    continue
                source = str(row.get("timestamp") or row.get("timestamp_text") or "")
                row["timestamp_text"] = self._localization.formatTimestamp(source)
                if row.get("result") is not None:
                    row["result"] = translate(row["result"])
                if row.get("cause"):
                    row["cause"] = translate(row["cause"])

        return localized

    @staticmethod
    def _empty_report_snapshot() -> dict[str, Any]:
        """Provide a type-stable QML model before the first database read."""

        return {
            "range": {"key": "today", "label": "Today"},
            "recipe": VistaReportsFacade.ALL_RECIPES,
            "recipes": [VistaReportsFacade.ALL_RECIPES],
            "summary": {"total": 0, "pass": 0, "fail": 0, "pass_rate": 0.0},
            "timeline_categories": VistaReportsFacade.timeline_categories(),
            "failure_causes": [],
            "failure_breakdown": [],
            "timeline": [],
            "events": [],
            "history_total": 0,
            "history_truncated": False,
        }

    def _refresh_calibration_snapshot(self) -> None:
        self._calibration_preview = {}
        target = self._calibration_recipe or self._current_recipe
        try:
            self._calibration_snapshot = self._calibration_facade.snapshot(target)
            setup_status = self._recipe_creation_service.setup_status(target)
            self._calibration_message = (
                setup_status.message
                if setup_status.setup_required
                else str(self._calibration_snapshot.get("message") or "Calibration facts loaded from the approved recipe.")
            )
        except Exception as exc:
            self._calibration_snapshot = self._calibration_facade.snapshot("")
            self._calibration_message = f"Calibration details unavailable: {exc}"
        self.calibrationDataChanged.emit()
        self.calibrationChanged.emit()

    def _set_calibration_workflow_failure(self, recipe: str, message: str) -> None:
        self._calibration_workflow_result = {
            "succeeded": False,
            "recipe": recipe,
            "message": message,
            "state": "",
            "errors": [message],
        }
        self._calibration_message = message
        self.calibrationChanged.emit()

    def _on_settings_service_changed(self) -> None:
        settings = self._settings_service.settings
        self._decision_confirmation_s = settings.decision_confirmation_seconds
        self._rearm_after_s = settings.clear_station_seconds
        self._localization.update_preferences(
            language=settings.language,
            use_jalali_calendar=settings.use_jalali_calendar,
        )
        self._settings_message = "Preferences saved for this workstation."
        self.settingsChanged.emit()
        # Jalali mode changes the work-week boundary (Saturday–Friday), so a
        # report can represent a different real range even if its tab is still
        # labelled "Week".
        self.refresh_reports()

    def _update_settings(self, **values: Any) -> None:
        try:
            self._settings_service.update(**values)
        except (KeyError, TypeError, ValueError, VistaSettingsPersistenceError) as exc:
            self._settings_message = f"Preference was not saved: {exc}"
            self.settingsChanged.emit()

    def _load_recipe(self, recipe_name: str) -> None:
        try:
            recipe = self._recipe_manager.load(recipe_name)
            self._engine.set_recipe(recipe)
            self._current_recipe = recipe.name
            if not self._calibration_recipe:
                self._calibration_recipe = recipe.name
            self._status_code = "READY"
            self._status_text = "Recipe loaded · ready for inspection"
        except Exception as exc:
            self._engine.recipe = None
            self._current_recipe = ""
            self._status_code = "SETUP_REQUIRED"
            self._status_text = f"Recipe load failed: {exc}"
        self._refresh_calibration_snapshot()
        self._configure_calibration_engine()
        self.inspectionChanged.emit()
        self.manualTestChanged.emit()

    def _configure_calibration_engine(self) -> None:
        """Load the selected setup recipe without changing Auto's engine."""

        recipe = None
        load_error = ""
        target = self._calibration_recipe or self._current_recipe
        if target:
            try:
                recipe = load_staged_vision_recipe(self._recipe_manager, target)
                if recipe is None:
                    recipe = self._recipe_manager.load(target)
            except Exception as exc:
                load_error = f"Calibration recipe could not be loaded: {exc}"
        self._calibration_saved_recipe = recipe
        self._reset_processing_source()
        self._processing_message = (
            "Unsaved adjustments · preview only" if self._processing_draft()
            else "Adjustments are preview-only until saved to this recipe."
        )
        if not any(stage["key"] == self._processing_stage for stage in self.calibrationProcessingStages):
            self._processing_stage = "base_closed"
        self._apply_calibration_engine_recipe()
        self._schedule_calibration_refresh(reset_engine=True, invalidate=True)
        self.processingControlsChanged.emit()
        self.processingChanged.emit()
        if recipe is None:
            self._calibration_result_code = "SETUP_REQUIRED"
            self._calibration_status = load_error or "Load a recipe to start diagnostics"
            self._calibration_metrics = []

    def _processing_draft(self) -> dict[str, float]:
        recipe = self._calibration_saved_recipe
        return self._processing_drafts.setdefault(recipe.config_path, {}) if recipe is not None else {}

    def _reset_processing_source(self) -> None:
        self._processing_source = "LIVE"
        self._processing_sample = None
        self._processing_show_saved = False
        self._processing_output = None
        self._processing_stage_ready = False
        self._processing_revision += 1

    def _schedule_calibration_refresh(self, *, reset_engine: bool = False, invalidate: bool = False) -> None:
        self._calibration_refresh_pending = True
        self._calibration_reset_pending |= reset_engine
        if invalidate:
            self._processing_revision += 1
            self._processing_output = None
            self._processing_stage_ready = False
        if self._calibration_live_active and not self._preview_timer.isActive() and not self._offline_processing_timer.isActive():
            self._offline_processing_timer.start()

    def _apply_calibration_engine_recipe(self) -> None:
        recipe = self._calibration_saved_recipe
        if recipe is None:
            self._calibration_engine.recipe = None
            return
        self._calibration_engine.set_recipe(recipe)
        self._calibration_engine.settings.stable_need = 1

    def _run_processing_frame(self, frame: Any, recipe: Optional[Recipe]) -> QCFrameOutput:
        if recipe is not None:
            self._processing_engine.set_recipe(recipe)
        out = self._processing_engine.process_frame(frame)
        return replace(out, stab_info=dict(out.stab_info or {}))

    def _submit_processing_frame(self, frame: Any, recipe: Recipe) -> None:
        updated = None
        if self._calibration_reset_pending:
            config = dict(recipe.cfg)
            if not self._processing_show_saved:
                config.update(self._processing_draft())
            updated = replace(recipe, cfg=config)
            self._calibration_reset_pending = False
        revision = self._processing_revision
        self._processing_job = self._processing_executor.submit(self._run_processing_frame, frame, updated)
        self._processing_job.add_done_callback(lambda job: self._processingFinished.emit(revision, job))

    @Slot(int, object)
    def _receive_processing_frame(self, revision: int, job: Future[QCFrameOutput]) -> None:
        self._processing_job = None
        if not self._calibration_live_active or self._calibration_view_mode != "PROC" or self._running or self._shutting_down:
            return
        if revision == self._processing_revision:
            had_frame = self._processing_output is not None
            try:
                out = job.result()
                self._processing_output = out
                self._update_calibration_result(out)
            except Exception as exc:
                self._processing_output = None
                self._set_calibration_processing_fault(exc)
            self._display_processing_stage()
            if had_frame != (self._processing_output is not None):
                self.processingChanged.emit()
            self.calibrationChanged.emit()
        if self._calibration_refresh_pending and not self._preview_timer.isActive():
            self._offline_processing_timer.start()

    def _display_processing_stage(self) -> None:
        out = self._processing_output
        image = None
        if out is not None:
            if self._processing_stage == "detections":
                image = out.overlay_bgr
            else:
                feeds = (out.proc_payload or {}).get("feeds", {})
                image = feeds.get(self._processing_stage, {}).get("image")
        ready = image is not None and image.size > 0
        if ready:
            self._publish_display_frame(image)
        if ready != self._processing_stage_ready:
            self._processing_stage_ready = ready
            self.processingChanged.emit()

    def _publish_display_frame(self, frame: Any) -> None:
        self._frame_provider.set_bgr_frame(frame)
        self._image_version += 1
        self.imageVersionChanged.emit()

    def _on_manual_frame_captured(self, worker: Optional[VistaManualCaptureWorker], frame: Any) -> None:
        if worker is not None and worker is not self._manual_capture_worker:
            return
        recipe = self._engine.recipe
        if recipe is None:
            self._manual_busy = False
            self._manual_result_code = "SETUP_REQUIRED"
            self._manual_status = "Recipe became unavailable before diagnostic processing"
            self.manualTestChanged.emit()
            return

        try:
            # A diagnostic run intentionally uses an isolated engine.  It has
            # the identical loaded recipe but no Auto Mode stabilizer history,
            # cannot alter the active confidence cycle, and never records a
            # production report.  One stable frame is enough for a technician
            # to inspect measurement values in this explicit one-shot tool.
            diagnostic_engine = QCPreviewEngine()
            diagnostic_engine.set_recipe(recipe)
            diagnostic_engine.settings.stable_need = 1
            diagnostic_engine.settings.view_mode = self._manual_view_mode
            diagnostic_engine.settings.compute_proc = self._manual_view_mode == "PROC"
            out = diagnostic_engine.process_frame(frame)
            display = frame
            if self._manual_view_mode == "PROC" and getattr(out, "proc_bgr", None) is not None:
                display = out.proc_bgr
            elif self._manual_view_mode == "OVERLAY" and getattr(out, "overlay_bgr", None) is not None:
                display = out.overlay_bgr
            elif self._manual_view_mode == "RAW" and getattr(out, "raw_bgr", None) is not None:
                display = out.raw_bgr

            self._frame_provider.set_bgr_frame(display)
            self._image_version += 1
            self.imageVersionChanged.emit()
            state = str(getattr(out, "state", "SEARCH") or "SEARCH").upper()
            self._manual_result_code = state
            self._manual_status = str(getattr(out, "status_text", "Diagnostic run complete") or "Diagnostic run complete")
            stab = getattr(out, "stab_info", None)
            metrics = stab.get("inspection_metrics") if isinstance(stab, dict) else []
            self._manual_metrics = [
                {
                    "label": str(metric.get("label", "MEASUREMENT")),
                    "value": str(metric.get("value", "—")),
                    "limit": str(metric.get("limit", "")),
                    "passed": bool(metric.get("passed")) if metric.get("passed") is not None else False,
                    "direction": str(metric.get("direction", "")),
                    "signedValue": str(metric.get("signed_value", "")),
                }
                for metric in metrics or []
                if isinstance(metric, dict)
            ]
            if not self._manual_metrics and state == "SEARCH":
                self._manual_status = "No baseplate measurement found in this diagnostic frame"
        except Exception as exc:
            self._manual_result_code = "FAULT"
            self._manual_status = f"Diagnostic processing failed: {exc}"
            self._manual_metrics = []
        finally:
            self._manual_busy = False
            self.manualTestChanged.emit()

    def _on_manual_capture_failed(self, worker: VistaManualCaptureWorker, message: str) -> None:
        if worker is not self._manual_capture_worker:
            return
        self._manual_busy = False
        self._manual_result_code = "CAMERA_FAULT"
        self._manual_status = message or "Camera did not provide a diagnostic frame"
        self._manual_metrics = []
        self.manualTestChanged.emit()

    def _on_manual_capture_finished(self, worker: VistaManualCaptureWorker) -> None:
        if worker is not self._manual_capture_worker:
            return
        self._manual_capture_worker = None
        self._manual_busy = False
        self.manualTestChanged.emit()

    def _warm_camera(self) -> None:
        """Open the shared stream during startup so Start does not pay its cost."""

        if not self._shutting_down and self._camera_worker is None and self._manual_capture_worker is None:
            self._camera_message = "Warming camera in background"
            self._start_camera_worker()

    def _start_camera_worker(self) -> None:
        """Start the persistent shared capture worker without blocking QML."""

        worker = VistaCameraWorker(self)
        self._camera_worker = worker
        worker.connected.connect(
            lambda active_worker=worker: self._on_camera_connected(active_worker),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            lambda message, active_worker=worker: self._on_camera_failed(active_worker, message),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.frameUnavailable.connect(
            lambda message, active_worker=worker: self._on_camera_frame_unavailable(active_worker, message),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.finished.connect(
            lambda active_worker=worker: self._on_camera_worker_finished(active_worker),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.start()

    def _stop_camera_worker(self) -> None:
        worker = self._camera_worker
        if worker is not None:
            worker.stop()

    def _on_camera_connected(self, worker: VistaCameraWorker) -> None:
        if worker is not self._camera_worker:
            return
        self._camera_ready = True
        self._camera_connecting = False
        self._preview_timer.start()
        if not self._camera_start_requested:
            self._camera_message = "Camera warm · live preview ready"
            self.inspectionChanged.emit()
            self.manualTestChanged.emit()
            return
        self._begin_inspection()

    def _begin_inspection(self) -> None:
        """Enter Auto Mode from an already-open camera session."""

        if self._camera_worker is None or not self._camera_ready:
            return
        self._camera_connecting = False
        self._camera_start_requested = False
        self._running = True
        self._last_camera_frame_sequence = 0
        self._status_code = "TRACKING"
        self._status_text = "Waiting for glass detection"
        self._cycle_text = "READY FOR NEXT GLASS"
        self._camera_message = "Camera connected · live frames starting"
        self._reset_cycle_state()
        self._timer.start()
        self.inspectionChanged.emit()
        self.manualTestChanged.emit()

    def _on_camera_failed(self, worker: VistaCameraWorker, message: str) -> None:
        if worker is not self._camera_worker:
            return
        start_was_requested = self._camera_start_requested
        self._camera_ready = False
        self._camera_connecting = False
        self._camera_start_requested = False
        self._running = False
        self._timer.stop()
        if start_was_requested:
            self._status_code = "CAMERA_FAULT"
            self._status_text = "Camera unavailable · check USB connection"
            self._camera_message = message or "Camera opening failed"
        else:
            self._status_code = "CAMERA_FAULT"
            self._status_text = "Camera unavailable · connect camera before inspection"
            self._camera_message = message or "Background camera warm-up failed"
        self.inspectionChanged.emit()
        self.manualTestChanged.emit()

    def _on_camera_frame_unavailable(self, worker: VistaCameraWorker, message: str) -> None:
        if worker is not self._camera_worker or not self._running:
            return
        self._status_code = "CAMERA_FAULT"
        self._status_text = "Camera frame unavailable"
        self._camera_message = message or "Camera read failed"
        self._publish_idle_telemetry(LiveInspectionState.CAMERA_FAULT, self._status_text)
        self.inspectionChanged.emit()

    def _on_camera_worker_finished(self, worker: VistaCameraWorker) -> None:
        if worker is not self._camera_worker:
            return
        was_running = self._running
        self._camera_worker = None
        self._camera_ready = False
        self._camera_connecting = False
        self._last_camera_frame_sequence = 0
        self._last_preview_frame_sequence = 0
        self._preview_timer.stop()
        if was_running:
            self._running = False
            self._timer.stop()
            self._status_code = "CAMERA_FAULT"
            self._status_text = "Camera session stopped unexpectedly"
            self._camera_message = "Camera disconnected"
        elif not self._shutting_down:
            self._status_code = "CAMERA_FAULT"
            self._status_text = "Camera session stopped unexpectedly"
            self._camera_message = "Camera disconnected"
        self.inspectionChanged.emit()
        self.manualTestChanged.emit()

    def _publish_standby_preview(self) -> None:
        """Publish standby frames or isolated live Calibration diagnostics."""

        if self._running or self._manual_busy or self._shutting_down:
            return
        processing = self._calibration_live_active and self._calibration_view_mode == "PROC"
        if processing and self._processing_job is not None:
            return  # The next tick will take the newest camera frame, not queue this one.
        refresh = self._calibration_live_active and self._calibration_refresh_pending
        if processing and self._processing_sample is not None:
            if not refresh:
                return
            frame = self._processing_sample
        else:
            if self._camera_worker is None or not self._camera_ready:
                return
            frame_sequence, frame = self._camera_worker.take_latest_frame()
            if frame is None or (not refresh and frame_sequence == self._last_preview_frame_sequence):
                return
            self._last_preview_frame_sequence = frame_sequence
        self._calibration_refresh_pending = False
        if processing:
            if self._calibration_saved_recipe is not None:
                self._submit_processing_frame(frame, self._calibration_saved_recipe)
            return
        display = frame
        if self._calibration_live_active and self._calibration_engine.recipe is not None:
            try:
                out = self._calibration_engine.process_frame(frame)
                self._update_calibration_result(out)
                if self._calibration_view_mode == "OVERLAY" and getattr(out, "overlay_bgr", None) is not None:
                    display = out.overlay_bgr
                elif self._calibration_view_mode == "RAW" and getattr(out, "raw_bgr", None) is not None:
                    display = out.raw_bgr
            except Exception as exc:
                self._set_calibration_processing_fault(exc)
            self.calibrationChanged.emit()
        self._publish_display_frame(display)

    def _update_calibration_result(self, out: QCFrameOutput) -> None:
        state = str(getattr(out, "state", "SEARCH") or "SEARCH").upper()
        self._calibration_result_code = "TRACKING" if state == "TRACK" else state
        self._calibration_status = str(getattr(out, "status_text", "") or "Live calibration diagnostics")
        stab = getattr(out, "stab_info", None)
        metrics = stab.get("inspection_metrics") if isinstance(stab, dict) else []
        self._calibration_metrics = [
            {
                "label": str(metric.get("label", "MEASUREMENT")),
                "value": str(metric.get("value", "—")),
                "limit": str(metric.get("limit", "")),
                "passed": bool(metric.get("passed")),
                "direction": str(metric.get("direction", "")),
                "signedValue": str(metric.get("signed_value", "")),
            }
            for metric in metrics or []
            if isinstance(metric, dict)
        ]
        if self._has_fresh_baseplate_evidence(out):
            self._calibration_baseplate_text = "Baseplate detected"
        elif state == "SETUP":
            self._calibration_baseplate_text = "Recipe setup required"
        else:
            self._calibration_baseplate_text = "Baseplate not detected · searching"

    def _set_calibration_processing_fault(self, exc: Exception) -> None:
        self._calibration_result_code = "FAULT"
        self._calibration_status = f"Calibration diagnostics failed: {exc}"
        self._calibration_baseplate_text = "Detection unavailable"
        self._calibration_metrics = []

    def _process_frame(self) -> None:
        if not self._running or self._camera_worker is None:
            return
        frame_sequence, frame = self._camera_worker.take_latest_frame()
        if frame is None or frame_sequence == self._last_camera_frame_sequence:
            return
        self._last_camera_frame_sequence = frame_sequence

        try:
            out = self._engine.process_frame(frame)
        except Exception as exc:
            self._status_code = "CAMERA_FAULT"
            self._status_text = "Inspection engine error"
            self._camera_message = str(exc)
            self._publish_idle_telemetry(LiveInspectionState.CAMERA_FAULT, self._status_text)
            self.inspectionChanged.emit()
            return

        glass_present = self._glass_present_from_out(out)
        confidence, confirmed = self._update_confidence(out, glass_present)
        self._baseplate_missing_elapsed = self._update_baseplate_presence(out, glass_present)
        self._publish_live_telemetry(out, confidence, glass_present)
        self._update_cycle_and_record(out, glass_present, confirmed)
        self._update_live_display(out, confidence, confirmed, glass_present)

        display = out.overlay_bgr if getattr(out, "overlay_bgr", None) is not None else frame
        self._frame_provider.set_bgr_frame(display)
        self._image_version += 1
        self.imageVersionChanged.emit()
        self.inspectionChanged.emit()

    def _glass_present_from_out(self, out: Any) -> bool:
        stab_info = getattr(out, "stab_info", None)
        if isinstance(stab_info, dict) and "measurement_datum_valid" in stab_info:
            return self._has_current_notch_evidence(out)
        state = str(getattr(out, "state", "") or "").upper()
        if state in {"TRACK", "PASS", "FAIL"}:
            return True
        return self._has_current_notch_evidence(out)

    def _has_current_notch_evidence(self, out: Any) -> bool:
        """Use validated engine evidence; keep the old contract for old outputs."""
        stab_info = getattr(out, "stab_info", None)
        if isinstance(stab_info, dict) and "measurement_datum_valid" in stab_info:
            return bool(stab_info["measurement_datum_valid"])
        if not isinstance(stab_info, dict) or not bool(stab_info.get("glass_presence_confirmed")):
            return False
        try:
            checked_frame = int(stab_info["glass_presence_checked_frame"])
            engine_frame = int(stab_info["engine_frame_index"])
            cadence = max(1, int(self._engine.settings.stab_every_n))
            return 0 <= engine_frame - checked_frame <= cadence + 1
        except Exception:
            return False

    @staticmethod
    def _has_fresh_baseplate_evidence(out: Any) -> bool:
        stab = getattr(out, "stab_info", None)
        if isinstance(stab, dict) and "baseplate_fresh" in stab:
            return bool(stab["baseplate_fresh"]) and not bool(stab.get("baseplate_held"))
        debug = getattr(out, "detector_dbg", None)
        if isinstance(debug, dict):
            hysteresis = debug.get("baseplate_hysteresis") or {}
            if bool(debug.get("held")) or bool(hysteresis.get("held")):
                return False
            if "fresh_candidate" in debug:
                return bool(debug["fresh_candidate"])
        # Older engines represented current plate evidence using their state.
        return (
            getattr(out, "center_rel", None) is not None
            or str(getattr(out, "state", "") or "").upper() in {"TRACK", "PASS", "FAIL"}
        )

    def _has_missing_baseplate_evidence(self, out: Any, glass_present: bool) -> bool:
        if str(getattr(out, "state", "") or "").upper() != "SEARCH" or not glass_present:
            return False
        stab = getattr(out, "stab_info", None)
        if isinstance(stab, dict) and "measurement_datum_valid" in stab and not self._has_current_notch_evidence(out):
            return False
        return not self._has_fresh_baseplate_evidence(out)

    @staticmethod
    def _decision_field_color(
        pass_evidence: float,
        fail_evidence: float,
        baseplate_evidence: float,
        neutral_weight: float,
    ) -> str:
        """Mix the exact neutral/evidence shares used by the decision field."""

        neutral = (231, 165, 43)  # tracking amber
        pass_color = (43, 203, 127)
        fail_color = (216, 75, 91)
        baseplate_color = (128, 70, 27)
        weights = (
            max(0.0, float(neutral_weight)),
            max(0.0, float(pass_evidence)),
            max(0.0, float(fail_evidence)),
            max(0.0, float(baseplate_evidence)),
        )
        total = sum(weights)
        if total <= 0.0001:
            return "#E7A52B"
        mixed = tuple(
            round(
                (
                    neutral[index] * weights[0]
                    + pass_color[index] * weights[1]
                    + fail_color[index] * weights[2]
                    + baseplate_color[index] * weights[3]
                )
                / total
            )
            for index in range(3)
        )
        return "#{:02X}{:02X}{:02X}".format(*mixed)

    def _evidence_outcome(self, out: Any, glass_present: bool) -> Optional[str]:
        state = str(getattr(out, "state", "") or "").upper()
        stab = getattr(out, "stab_info", None)
        if isinstance(stab, dict) and "measurement_datum_valid" in stab:
            if not self._has_current_notch_evidence(out):
                return None
            if state in {"PASS", "FAIL"} and not bool(stab.get("measurement_valid")):
                return None
        if state in {"PASS", "FAIL"}:
            return state if self._has_fresh_baseplate_evidence(out) else None
        if self._has_missing_baseplate_evidence(out, glass_present):
            return "BASEPLATE"
        return None

    def _update_confidence(self, out: Any, glass_present: bool) -> tuple[int, bool]:
        now = time.monotonic()
        elapsed = 0.0 if self._confidence_last_updated is None else min(
            0.25, max(0.0, now - self._confidence_last_updated)
        )
        self._confidence_last_updated = now
        outcome = self._evidence_outcome(out, glass_present)
        gain_per_second = 1.0 / max(0.2, self._decision_confirmation_s)
        decay_per_second = 0.18 if outcome is None else 0.46
        for key, score in self._confidence_scores.items():
            score += gain_per_second * elapsed if key == outcome else -decay_per_second * elapsed
            self._confidence_scores[key] = max(0.0, min(1.0, score))

        value = float(self._confidence_scores.get(outcome, 0.0)) if outcome else 0.0
        confirmed = bool(outcome in {"PASS", "FAIL"} and value >= 0.999)
        percent = int(min(100.0, value * 100.0))
        return (min(99, percent) if outcome in {"PASS", "FAIL"} and not confirmed else percent, confirmed)

    def _update_baseplate_presence(self, out: Any, glass_present: bool) -> float:
        if not self._has_missing_baseplate_evidence(out, glass_present) or self._report_terminal_recorded:
            self._baseplate_missing_since = None
            return 0.0
        now = time.monotonic()
        if self._baseplate_missing_since is None:
            self._baseplate_missing_since = now
        return max(0.0, now - self._baseplate_missing_since)

    def _update_cycle_and_record(self, out: Any, glass_present: bool, decision_confirmed: bool) -> None:
        state = str(getattr(out, "state", "") or "").upper()
        now = time.monotonic()
        if state == "SEARCH" and not glass_present:
            if self._clear_since is None:
                self._clear_since = now
            if self._report_terminal_recorded and self._plc_service.status().awaiting_acknowledgement:
                self._cycle_text = "RESULT SAVED · WAITING FOR PLC ACKNOWLEDGEMENT"
            elif self._report_terminal_recorded and now - self._clear_since >= self._rearm_after_s:
                self._reset_cycle_state()
                self._cycle_text = "READY FOR NEXT GLASS"
            elif self._report_terminal_recorded:
                self._cycle_text = f"CLEARING STATION · {max(0.0, self._rearm_after_s - (now - self._clear_since)):.1f}s"
            else:
                self._cycle_text = "READY FOR NEXT GLASS"
            return

        self._clear_since = None
        if self._report_terminal_recorded:
            self._cycle_text = "RESULT SAVED · HOLDING CURRENT GLASS"
            return
        self._cycle_text = "INSPECTING CURRENT GLASS" if glass_present else "READY FOR NEXT GLASS"

        if state in {"PASS", "FAIL"} and decision_confirmed and self._evidence_outcome(out, glass_present) == state:
            self._record_terminal_result(out, state)
        elif (
            self._has_missing_baseplate_evidence(out, glass_present)
            and self._baseplate_missing_elapsed >= self._track_alarm_after_s
        ):
            self._record_baseplate_missing(out)

    def _record_terminal_result(self, out: Any, state: str) -> None:
        if self._report_terminal_recorded or self._evidence_outcome(out, self._glass_present_from_out(out)) != state:
            return
        stab = getattr(out, "stab_info", None)
        metrics = stab.get("inspection_metrics") if isinstance(stab, dict) else []
        failed_labels = [
            str(metric.get("label", "")).replace(" OFFSET", "").strip()
            for metric in metrics or []
            if isinstance(metric, dict) and metric.get("passed") is False
        ]
        cause = " + ".join(dict.fromkeys(label for label in failed_labels if label)) if state == "FAIL" else ""
        cause = cause or ("Outside recipe limits" if state == "FAIL" else "")
        self._commit_report(out, result=state, cause=cause, metrics=metrics or [])

    def _record_baseplate_missing(self, out: Any) -> None:
        if self._report_terminal_recorded or not self._has_missing_baseplate_evidence(out, self._glass_present_from_out(out)):
            return
        self._commit_report(
            out,
            result="FAIL",
            cause="BASEPLATE NOT FOUND",
            metrics=[{"label": "BASEPLATE NOT FOUND", "passed": False}],
            outcome=InspectionOutcome.BASEPLATE_NOT_FOUND,
        )

    def _commit_report(
        self,
        out: Any,
        *,
        result: str,
        cause: str,
        metrics: list[dict[str, Any]],
        outcome: Optional[InspectionOutcome] = None,
    ) -> None:
        try:
            event_id = self._report_store.record_result(
                result=result,
                recipe=self._current_recipe,
                cause=cause,
                metrics=metrics,
            )
        except Exception as exc:
            self._status_code = "FAIL"
            self._status_text = f"Inspection result could not be saved: {exc}"
            return

        self._report_terminal_recorded = True
        result_label = "BASEPLATE NOT FOUND" if outcome == InspectionOutcome.BASEPLATE_NOT_FOUND else result
        timestamp = datetime.now().strftime("%H:%M:%S")
        self._last_saved = f"{timestamp} · {result_label}" + (f" · {cause}" if cause else "")
        self._last_saved_result = result_label
        self._cycle_text = "RESULT SAVED · HOLDING CURRENT GLASS"
        plc_outcome = outcome or (InspectionOutcome.PASS if result == "PASS" else InspectionOutcome.FAIL)
        try:
            decision = build_decision_from_output(
                out,
                outcome=plc_outcome,
                recipe=self._current_recipe,
                report_event_id=event_id,
                failure_cause=cause,
                confidence_percent=self._confidence_percent,
            )
            self._plc_service.submit_terminal_result(decision)
        except Exception:
            # A configured PLC handoff must never erase a durable inspection
            # record; it remains visible through the cycle/status UI.
            pass
        self.refresh_reports()

    def _update_live_display(self, out: Any, confidence: int, confirmed: bool, glass_present: bool) -> None:
        state = str(getattr(out, "state", "") or "").upper()
        self._confidence_percent = confidence
        stab = getattr(out, "stab_info", None)
        metrics = stab.get("inspection_metrics") if isinstance(stab, dict) else []
        if isinstance(stab, dict) and "measurement_datum_valid" in stab and not (
            self._has_current_notch_evidence(out)
            and self._has_fresh_baseplate_evidence(out)
            and bool(stab.get("measurement_valid"))
        ):
            metrics = []
            if state in {"TRACK", "PASS", "FAIL"}:
                state = "SEARCH"
        self._inspection_metrics = [
            {
                "label": str(metric.get("label", "MEASUREMENT")),
                "value": str(metric.get("value", "—")),
                "limit": str(metric.get("limit", "")),
                "passed": bool(metric.get("passed")) if metric.get("passed") is not None else False,
                "direction": str(metric.get("direction", "")),
                "signedValue": str(metric.get("signed_value", "")),
            }
            for metric in metrics or []
            if isinstance(metric, dict)
        ]
        values = {str(metric.get("label", "")).replace(" OFFSET", "").upper(): metric for metric in metrics or [] if isinstance(metric, dict)}
        self._delta_x = str(values.get("X", {}).get("value", "—"))
        self._delta_y = str(values.get("Y", {}).get("value", "—"))
        self._angle = str(values.get("ANGLE", {}).get("value", "—"))

        if state == "SEARCH" and self._has_missing_baseplate_evidence(out, glass_present):
            self._status_code = "BASEPLATE_MISSING" if self._baseplate_missing_elapsed >= self._track_alarm_after_s else "BASEPLATE_WARNING"
            self._status_text = (
                "Fitted glass notch confirmed · baseplate not detected "
                f"({self._baseplate_missing_elapsed:.1f}s)"
            )
            self._baseplate_text = "Notch geometry confirmed · baseplate absent"
            if self._baseplate_missing_elapsed >= self._track_alarm_after_s:
                self._play_baseplate_alarm_if_enabled()
        elif state in {"PASS", "FAIL"}:
            self._status_code = state
            result_word = "confirmed" if confirmed else "candidate"
            self._status_text = f"{state} {result_word} · {confidence}% decision confidence"
            self._baseplate_text = "Baseplate detected"
        elif state == "TRACK":
            self._status_code = "TRACKING"
            self._status_text = "Verifying fitted notch and baseplate position"
            self._baseplate_text = "Baseplate detected" if glass_present else "Waiting for fitted glass notch"
        elif state == "SETUP":
            self._status_code = "SETUP_REQUIRED"
            self._status_text = "Recipe setup required"
            self._baseplate_text = "Waiting for recipe setup"
        else:
            self._status_code = "SEARCH"
            self._status_text = "Searching for fitted glass notch"
            self._baseplate_text = "Waiting for fitted glass notch"

    def _publish_live_telemetry(self, out: Any, confidence: int, glass_present: bool) -> None:
        try:
            stab = getattr(out, "stab_info", None)
            if isinstance(stab, dict) and "measurement_datum_valid" in stab and not (
                self._has_current_notch_evidence(out)
                and self._has_fresh_baseplate_evidence(out)
                and bool(stab.get("measurement_valid"))
            ):
                missing = self._has_missing_baseplate_evidence(out, glass_present)
                state = LiveInspectionState.SEARCHING
                if missing:
                    state = (
                        LiveInspectionState.BASEPLATE_MISSING
                        if self._baseplate_missing_elapsed >= self._track_alarm_after_s
                        else LiveInspectionState.BASEPLATE_WARNING
                    )
                elif str(getattr(out, "state", "") or "").upper() == "SETUP":
                    state = LiveInspectionState.SETUP_REQUIRED
                self._plc_service.update_live_telemetry(InspectionTelemetry(
                    state=state,
                    state_text=str(getattr(out, "status_text", "") or ""),
                    confidence_percent=confidence if missing else 0,
                    baseplate_detected=(
                        self._has_fresh_baseplate_evidence(out)
                        if self._has_current_notch_evidence(out) else None
                    ),
                ))
                return
            self._plc_service.update_live_telemetry(
                build_live_telemetry(
                    out,
                    confidence_percent=confidence,
                    glass_present=glass_present,
                    baseplate_alarm_active=self._baseplate_missing_elapsed >= self._track_alarm_after_s,
                )
            )
        except Exception:
            pass

    def _play_baseplate_alarm_if_enabled(self) -> None:
        """Play a rate-limited Windows alert only for a confirmed absence alarm."""

        if not self._settings_service.settings.alarm_sound_enabled:
            return
        now = time.monotonic()
        if now - self._last_alarm_sound < 0.8:
            return
        self._last_alarm_sound = now
        try:
            import winsound

            winsound.PlaySound("SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            # Sound must remain optional.  A missing OS sound device may never
            # interrupt inspection or the visual alarm path.
            pass

    def _publish_idle_telemetry(self, state: LiveInspectionState, text: str) -> None:
        try:
            self._plc_service.update_live_telemetry(InspectionTelemetry(state=state, state_text=text))
        except Exception:
            pass

    def _reset_cycle_state(self) -> None:
        self._report_terminal_recorded = False
        self._clear_since = None
        self._baseplate_missing_since = None
        self._baseplate_missing_elapsed = 0.0
        self._last_alarm_sound = 0.0
        self._confidence_scores = {"PASS": 0.0, "FAIL": 0.0, "BASEPLATE": 0.0}
        self._confidence_last_updated = None
        self._confidence_percent = 0
        self._inspection_metrics = []
