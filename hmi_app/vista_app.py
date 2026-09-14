"""Standalone QML application entry point for VG VISTA."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Property, QSize, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QSplashScreen

from hmi_app.vista_backend import VistaController
from hmi_app.vista_metadata import (
    AUTHOR,
    COMPANY_NAME,
    PRODUCT_NAME,
    PRODUCT_SUBTITLE,
    PRODUCT_VERSION,
    RELEASE_DATE,
    brand_icon_path,
    font_directory,
    qml_directory,
)


_LATIN_FONT_FAMILY = "Segoe UI"
_PERSIAN_FONT_FAMILY = "Tahoma"


def _load_bundled_fonts(app: QApplication) -> tuple[str, str]:
    """Register the fonts shipped with VG VISTA and return safe family names."""
    loaded: dict[str, str] = {}
    for key, filename in (
        ("latin", "Inter-Variable.ttf"),
        # Qt 6 on Windows registers both static Vazirmatn faces when Bold is
        # loaded first; the opposite order can reject the second face.
        ("persian", "Vazirmatn-Bold.ttf"),
        ("persian", "Vazirmatn-Regular.ttf"),
    ):
        font_path = font_directory() / filename
        font_id = QFontDatabase.addApplicationFont(str(font_path)) if font_path.is_file() else -1
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        if families:
            if key not in loaded:
                loaded[key] = families[0]
        else:
            print(f"VG VISTA: bundled font could not be loaded: {font_path}", file=sys.stderr)

    fallback = app.font().family()
    return loaded.get("latin", fallback), loaded.get("persian", loaded.get("latin", fallback))


class StartupState(QObject):
    """Expose real, monotonic startup milestones to the QML splash."""

    progressChanged = Signal()  # noqa: N815 - QML-facing signal spelling
    stageChanged = Signal()  # noqa: N815 - QML-facing signal spelling
    completeChanged = Signal()  # noqa: N815 - QML-facing signal spelling

    def __init__(self, *, windowed: bool) -> None:
        super().__init__()
        self._windowed = windowed
        self._progress = 0.0
        self._stage = "Preparing VG VISTA"
        self._complete = False

    @Property(float, notify=progressChanged)
    def progress(self) -> float:
        return self._progress

    @Property(str, notify=stageChanged)
    def stage(self) -> str:
        return self._stage

    @Property(bool, notify=completeChanged)
    def complete(self) -> bool:
        return self._complete

    @Property(bool, constant=True)
    def windowed(self) -> bool:
        """Whether the explicit developer windowed override is active."""
        return self._windowed

    def set_stage(self, progress: float, stage: str) -> None:
        """Advance to a completed initialization milestone without regressing."""
        requested_progress = min(1.0, max(0.0, float(progress)))
        if requested_progress < self._progress:
            return
        bounded_progress = max(self._progress, requested_progress)
        if bounded_progress != self._progress:
            self._progress = bounded_progress
            self.progressChanged.emit()
        if stage != self._stage:
            self._stage = stage
            self.stageChanged.emit()

    def finish(self) -> None:
        """Mark the first rendered QML frame as ready for the operator."""
        self.set_stage(1.0, "Ready")
        if not self._complete:
            self._complete = True
            self.completeChanged.emit()


def _windowed_override() -> bool:
    """Return the intentionally narrow developer-only windowed escape hatch."""
    return os.environ.get("VG_VISTA_WINDOWED", "").strip() == "1"


def _startup_splash_pixmap(size: QSize, progress: float, stage: str) -> QPixmap:
    """Render a bounded, determinate native handoff surface.

    It is drawn at the eventual window size so the default fullscreen startup
    never briefly exposes a small, windowed splash behind the QML window.
    """
    width = max(1, size.width())
    height = max(1, size.height())
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor("#090E13"))
    painter = QPainter(pixmap)
    try:
        scale = max(0.65, min(1.15, width / 1000, height / 680))
        center_x = width // 2
        content_height = int(420 * scale)
        content_top = (height - content_height) // 2
        logo_size = int(148 * scale)
        title_y = content_top + logo_size + int(20 * scale)
        subtitle_y = title_y + int(52 * scale)
        track_y = subtitle_y + int(68 * scale)
        track_width = min(width - int(64 * scale), int(320 * scale))
        track_height = max(4, int(5 * scale))
        track_x = center_x - track_width // 2
        bounded_progress = max(0.0, min(1.0, progress))

        painter.fillRect(0, 0, width, max(4, int(7 * scale)), QColor("#20A7F5"))
        painter.setBrush(QColor("#0D2639"))
        painter.setPen(Qt.PenStyle.NoPen)
        circle_size = max(width, height)
        painter.drawEllipse(width - circle_size // 2, -circle_size // 3, circle_size, circle_size)

        logo = QPixmap(str(brand_icon_path()))
        if not logo.isNull():
            painter.drawPixmap(
                center_x - logo_size // 2,
                content_top,
                logo_size,
                logo_size,
                logo,
            )

        painter.setPen(QColor("#F2F7FB"))
        painter.setFont(QFont("Segoe UI Semibold", max(22, int(38 * scale))))
        painter.drawText(0, title_y, width, int(48 * scale), Qt.AlignmentFlag.AlignHCenter, PRODUCT_NAME)
        painter.setPen(QColor("#20A7F5"))
        painter.setFont(QFont("Segoe UI Semibold", max(9, int(12 * scale))))
        painter.drawText(
            0,
            subtitle_y,
            width,
            int(24 * scale),
            Qt.AlignmentFlag.AlignHCenter,
            PRODUCT_SUBTITLE.upper(),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2A3A49"))
        painter.drawRoundedRect(track_x, track_y, track_width, track_height, track_height / 2, track_height / 2)
        painter.setBrush(QColor("#20A7F5"))
        painter.drawRoundedRect(
            track_x,
            track_y,
            int(track_width * bounded_progress),
            track_height,
            track_height / 2,
            track_height / 2,
        )
        painter.setPen(QColor("#B3C1CC"))
        painter.setFont(QFont("Segoe UI Semibold", max(9, int(10 * scale))))
        painter.drawText(
            0,
            track_y + int(16 * scale),
            width,
            int(20 * scale),
            Qt.AlignmentFlag.AlignHCenter,
            stage.upper(),
        )
        painter.setFont(QFont(_LATIN_FONT_FAMILY, max(9, int(10 * scale))))
        painter.drawText(
            0,
            track_y + int(54 * scale),
            width,
            int(20 * scale),
            Qt.AlignmentFlag.AlignHCenter,
            f"VERSION {PRODUCT_VERSION}  ·  RELEASED {RELEASE_DATE.upper()}",
        )
        painter.setPen(QColor("#778896"))
        painter.setFont(QFont("Segoe UI", max(9, int(10 * scale))))
        painter.drawText(
            0,
            track_y + int(80 * scale),
            width,
            int(20 * scale),
            Qt.AlignmentFlag.AlignHCenter,
            AUTHOR,
        )
    finally:
        painter.end()
    return pixmap


def _startup_splash(*, windowed: bool, progress: float, stage: str) -> QSplashScreen:
    """Show the native surface before the QML scene graph is available."""
    if windowed:
        size = QSize(760, 430)
    else:
        screen = QApplication.primaryScreen()
        size = screen.geometry().size() if screen is not None else QSize(1600, 960)

    splash = QSplashScreen(_startup_splash_pixmap(size, progress, stage), Qt.WindowType.WindowStaysOnTopHint)
    splash.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    if windowed:
        splash.show()
    else:
        splash.showFullScreen()
    return splash


def _refresh_startup_splash(splash: QSplashScreen, startup: StartupState) -> None:
    """Paint an actual completed milestone before the next blocking step."""
    splash.setPixmap(_startup_splash_pixmap(splash.size(), startup.progress, startup.stage))
    splash.repaint()
    QApplication.processEvents()


def main() -> int:
    global _LATIN_FONT_FAMILY, _PERSIAN_FONT_FAMILY
    # Windows' native Qt Quick Controls style does not permit the precise
    # styling used by VG VISTA's industrial design system.  Basic is bundled
    # with Qt, deterministic in an installed executable, and lets our QML
    # controls render exactly as designed on every workstation.
    QQuickStyle.setStyle("Basic")
    app = QApplication(sys.argv)
    app.setOrganizationName(COMPANY_NAME)
    app.setOrganizationDomain("venusglass.local")
    app.setApplicationName(PRODUCT_NAME)
    app.setApplicationDisplayName(PRODUCT_NAME)

    _LATIN_FONT_FAMILY, _PERSIAN_FONT_FAMILY = _load_bundled_fonts(app)
    app.setFont(QFont(_LATIN_FONT_FAMILY, 10))

    icon_path = brand_icon_path()
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    startup = StartupState(windowed=_windowed_override())
    splash = _startup_splash(
        windowed=startup.windowed,
        progress=startup.progress,
        stage=startup.stage,
    )
    app.processEvents()

    startup.set_stage(0.25, "Initialising inspection services")
    _refresh_startup_splash(splash, startup)
    repo_root = Path(__file__).resolve().parents[1]
    controller = VistaController(repo_root)
    startup.set_stage(0.60, "Inspection services initialised")
    _refresh_startup_splash(splash, startup)

    engine = QQmlApplicationEngine()
    engine.addImageProvider("inspection", controller.image_provider)
    engine.rootContext().setContextProperty("vista", controller)
    engine.rootContext().setContextProperty("i18n", controller.localization)
    engine.rootContext().setContextProperty("startup", startup)
    engine.rootContext().setContextProperty("vgLatinFontFamily", _LATIN_FONT_FAMILY)
    engine.rootContext().setContextProperty("vgPersianFontFamily", _PERSIAN_FONT_FAMILY)

    startup.set_stage(0.80, "Loading operator interface")
    _refresh_startup_splash(splash, startup)
    main_qml = qml_directory() / "Main.qml"
    engine.load(QUrl.fromLocalFile(str(main_qml)))
    if not engine.rootObjects():
        splash.close()
        controller.shutdown()
        return 1

    startup.set_stage(0.92, "Rendering operator interface")
    _refresh_startup_splash(splash, startup)
    root = engine.rootObjects()[0]
    frame_swapped = getattr(root, "frameSwapped", None)
    startup_finished = False

    def finish_startup() -> None:
        """Reveal content only after the QML splash has rendered once."""
        nonlocal startup_finished
        if startup_finished:
            return
        startup_finished = True
        startup.finish()
        splash.close()
        if frame_swapped is not None:
            try:
                frame_swapped.disconnect(finish_startup)
            except (RuntimeError, TypeError):
                pass

    if frame_swapped is not None:
        frame_swapped.connect(finish_startup)
    # A software renderer can omit frameSwapped.  This is a bounded fallback,
    # not a simulated progress loop; all prior stages reflect real work.
    QTimer.singleShot(2500, finish_startup)
    app.aboutToQuit.connect(controller.shutdown)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
