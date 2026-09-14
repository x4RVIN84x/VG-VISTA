"""Durable workstation preferences for the standalone VG VISTA runtime.

The QML interface must never imply that an operator preference was saved when
it was not.  This service therefore validates every value and commits it to a
small JSON file atomically before publishing the new in-memory snapshot.

It intentionally stores workstation preferences alongside the inspection
database (rather than beside an installed executable), so an application
upgrade cannot silently discard operator configuration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Iterable, Mapping
from uuid import uuid4

from PySide6.QtCore import QObject, Signal

from hmi_app.vista_metadata import workstation_data_directory


SETTINGS_FILE_NAME = "vista_settings.json"
SETTINGS_SCHEMA_VERSION = 1

# Keep the navigation keys stable.  QML labels may be translated or changed
# freely, while these identifiers remain safe to persist and restore.
DEFAULT_NAVIGATION_ORDER = ("auto", "calibration", "reports", "manual", "options")
SUPPORTED_LANGUAGES = ("en", "fa")

MIN_CONTROL_SIZE_PERCENT = 80
MAX_CONTROL_SIZE_PERCENT = 140
MIN_CONFIRMATION_SECONDS = 0.2
MAX_CONFIRMATION_SECONDS = 5.0
MIN_CLEAR_STATION_SECONDS = 1.0
MAX_CLEAR_STATION_SECONDS = 15.0


class VistaSettingsPersistenceError(RuntimeError):
    """Raised when a preference cannot be committed to durable storage."""


@dataclass(frozen=True, slots=True)
class VistaSettings:
    """Validated workstation preferences consumed by the QML bridge.

    These values do not include PLC endpoints, camera indexes, or any machine
    motion setting.  Those require a separately reviewed commissioning flow.
    """

    language: str = "en"
    use_jalali_calendar: bool = False
    alarm_sound_enabled: bool = True
    reduce_alarm_flashing: bool = False
    decision_confirmation_seconds: float = 1.0
    clear_station_seconds: float = 5.0
    control_size_percent: int = 100
    navigation_order: tuple[str, ...] = DEFAULT_NAVIGATION_ORDER

    def to_mapping(self) -> dict[str, Any]:
        """Return JSON/QML-safe primitives for the current settings."""
        data = asdict(self)
        data["navigation_order"] = list(self.navigation_order)
        return data


class VistaSettingsService(QObject):
    """Load, validate, persist, and publish VG VISTA workstation settings.

    ``changed`` is deliberately emitted only after a successful atomic write.
    A QML/controller layer can safely refresh its bindings from ``settings``
    when it receives the signal without presenting unsaved state to operators.
    """

    changed = Signal()

    def __init__(self, path: str | Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = RLock()
        self._path = Path(path) if path is not None else workstation_data_directory() / SETTINGS_FILE_NAME
        self._settings = VistaSettings()
        self._load_error = ""
        self.reload(emit=False)

    @property
    def path(self) -> Path:
        """Absolute path to the workstation-owned JSON settings file."""
        return self._path

    @property
    def settings(self) -> VistaSettings:
        """Return an immutable snapshot of the current validated settings."""
        with self._lock:
            return self._settings

    @property
    def load_error(self) -> str:
        """A recoverable load diagnostic, empty when the source was valid."""
        with self._lock:
            return self._load_error

    def as_mapping(self) -> dict[str, Any]:
        """Return a copied QML-friendly representation of the current state."""
        return self.settings.to_mapping()

    def reload(self, *, emit: bool = True) -> VistaSettings:
        """Reload settings from disk, retaining safe defaults on malformed data.

        A damaged preference file must not prevent a workstation from opening.
        The original file is left untouched for support investigation; the next
        explicit setting change replaces it through the normal atomic path.
        """
        with self._lock:
            previous = self._settings
            previous_error = self._load_error
            loaded, error = self._read_settings()
            self._settings = loaded
            self._load_error = error

        if emit and (loaded != previous or error != previous_error):
            self.changed.emit()
        return loaded

    def update(self, **values: Any) -> VistaSettings:
        """Validate and atomically persist one or more named preferences.

        Unknown field names are rejected rather than silently creating a
        setting that the inspection runtime cannot apply.
        """
        valid_fields = set(VistaSettings.__dataclass_fields__)
        unknown = set(values) - valid_fields
        if unknown:
            names = ", ".join(sorted(unknown))
            raise KeyError(f"Unsupported VG VISTA setting(s): {names}")

        with self._lock:
            candidate = self._normalise(replace(self._settings, **values))
            if candidate == self._settings and not self._load_error and self._path.exists():
                return self._settings
            self._write_settings(candidate)
            self._settings = candidate
            self._load_error = ""

        self.changed.emit()
        return candidate

    def restore_defaults(self) -> VistaSettings:
        """Persist and publish the approved default workstation preferences."""
        with self._lock:
            candidate = VistaSettings()
            if candidate == self._settings and not self._load_error and self._path.exists():
                return self._settings
            self._write_settings(candidate)
            self._settings = candidate
            self._load_error = ""

        self.changed.emit()
        return candidate

    def set_language(self, language: str) -> VistaSettings:
        return self.update(language=language)

    def set_jalali_calendar(self, enabled: bool) -> VistaSettings:
        return self.update(use_jalali_calendar=enabled)

    def set_alarm_sound_enabled(self, enabled: bool) -> VistaSettings:
        return self.update(alarm_sound_enabled=enabled)

    def set_reduce_alarm_flashing(self, enabled: bool) -> VistaSettings:
        return self.update(reduce_alarm_flashing=enabled)

    def set_decision_confirmation_seconds(self, seconds: float) -> VistaSettings:
        return self.update(decision_confirmation_seconds=seconds)

    def set_clear_station_seconds(self, seconds: float) -> VistaSettings:
        return self.update(clear_station_seconds=seconds)

    def set_navigation_order(self, order: Iterable[str]) -> VistaSettings:
        return self.update(navigation_order=tuple(order))

    def move_navigation_item(self, key: str, offset: int) -> VistaSettings:
        """Move a known navigation item by one or more positions safely."""
        current = list(self.settings.navigation_order)
        if key not in current:
            raise ValueError(f"Unknown navigation item: {key}")
        source = current.index(key)
        target = max(0, min(len(current) - 1, source + int(offset)))
        if source == target:
            return self.settings
        current.pop(source)
        current.insert(target, key)
        return self.set_navigation_order(current)

    @classmethod
    def _read_bool(cls, value: Any, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on"}:
                return True
            if normalized in {"0", "false", "no", "off"}:
                return False
            return default
        if value is None:
            return default
        return bool(value)

    @classmethod
    def _bounded_float(cls, value: Any, *, default: float, minimum: float, maximum: float) -> float:
        try:
            candidate = float(value)
        except (TypeError, ValueError):
            candidate = default
        candidate = max(minimum, min(maximum, candidate))
        return round(candidate, 1)

    @classmethod
    def _bounded_control_size(cls, value: Any) -> int:
        try:
            candidate = int(round(float(value)))
        except (TypeError, ValueError):
            candidate = VistaSettings().control_size_percent
        candidate = max(MIN_CONTROL_SIZE_PERCENT, min(MAX_CONTROL_SIZE_PERCENT, candidate))
        # Match the old HMI slider's five-percent increments.
        return int(round(candidate / 5.0) * 5)

    @classmethod
    def _normalise_navigation_order(cls, order: Any) -> tuple[str, ...]:
        if isinstance(order, str) or not isinstance(order, Iterable):
            requested: Iterable[Any] = ()
        else:
            requested = order

        normalized: list[str] = []
        for item in requested:
            key = str(item).strip().lower()
            if key in DEFAULT_NAVIGATION_ORDER and key not in normalized:
                normalized.append(key)
        normalized.extend(key for key in DEFAULT_NAVIGATION_ORDER if key not in normalized)
        return tuple(normalized)

    @classmethod
    def _normalise(cls, raw: VistaSettings | Mapping[str, Any]) -> VistaSettings:
        values: Mapping[str, Any]
        if isinstance(raw, VistaSettings):
            values = raw.to_mapping()
        else:
            values = raw

        language_value = str(values.get("language", "en") or "en").strip().lower()
        language = "fa" if language_value.startswith(("fa", "farsi", "persian")) else "en"

        defaults = VistaSettings()
        return VistaSettings(
            language=language,
            use_jalali_calendar=cls._read_bool(
                values.get("use_jalali_calendar"), defaults.use_jalali_calendar
            ),
            alarm_sound_enabled=cls._read_bool(
                values.get("alarm_sound_enabled"), defaults.alarm_sound_enabled
            ),
            reduce_alarm_flashing=cls._read_bool(
                values.get("reduce_alarm_flashing"), defaults.reduce_alarm_flashing
            ),
            decision_confirmation_seconds=cls._bounded_float(
                values.get("decision_confirmation_seconds"),
                default=defaults.decision_confirmation_seconds,
                minimum=MIN_CONFIRMATION_SECONDS,
                maximum=MAX_CONFIRMATION_SECONDS,
            ),
            clear_station_seconds=cls._bounded_float(
                values.get("clear_station_seconds"),
                default=defaults.clear_station_seconds,
                minimum=MIN_CLEAR_STATION_SECONDS,
                maximum=MAX_CLEAR_STATION_SECONDS,
            ),
            control_size_percent=cls._bounded_control_size(values.get("control_size_percent")),
            navigation_order=cls._normalise_navigation_order(values.get("navigation_order")),
        )

    def _read_settings(self) -> tuple[VistaSettings, str]:
        if not self._path.exists():
            return VistaSettings(), ""
        try:
            with self._path.open("r", encoding="utf-8") as source:
                payload = json.load(source)
            if not isinstance(payload, Mapping):
                raise ValueError("settings root must be a JSON object")
            # A newer schema can still provide compatible keys; do not block a
            # workstation from opening solely because it was last used by a
            # newer VG VISTA build.
            schema_version = payload.get("schema_version", SETTINGS_SCHEMA_VERSION)
            if not isinstance(schema_version, int) or schema_version < 1:
                raise ValueError("settings schema version is invalid")
            return self._normalise(payload), ""
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            return VistaSettings(), f"Could not read workstation settings: {error}"

    def _write_settings(self, settings: VistaSettings) -> None:
        payload = {"schema_version": SETTINGS_SCHEMA_VERSION, **settings.to_mapping()}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_name(f".{self._path.name}.{uuid4().hex}.tmp")
            try:
                with temporary.open("w", encoding="utf-8", newline="\n") as destination:
                    json.dump(payload, destination, ensure_ascii=False, indent=2, sort_keys=True)
                    destination.write("\n")
                    destination.flush()
                    os.fsync(destination.fileno())
                os.replace(temporary, self._path)
            finally:
                if temporary.exists():
                    temporary.unlink(missing_ok=True)
        except OSError as error:
            raise VistaSettingsPersistenceError(
                f"Could not save workstation settings to {self._path}: {error}"
            ) from error
