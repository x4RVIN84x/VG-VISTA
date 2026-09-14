"""Read-only calibration facts and validation helpers for the VG VISTA QML UI.

The original Widgets calibration page can capture a golden image and write a
recipe JSON file.  Those operations are intentionally *not* available through
this facade.  It gives the new QML user interface trustworthy, recipe-specific
calibration information while the audited capture/approval workflow is ported.

All dictionaries returned by this module contain only JSON/QML-friendly scalar
values, lists, and dictionaries.  No mutable recipe configuration is returned.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Optional

from hmi_app.core.models import Recipe
from hmi_app.core.recipe_manager import RecipeManager


_TOLERANCE_MAX_MM = 100.0
_TOLERANCE_MAX_DEG = 180.0


def _positive_float(value: Any) -> Optional[float]:
    """Return a finite positive float, or ``None`` for an invalid value."""

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0.0 else None


def _number(value: Any) -> Optional[float]:
    """Return a finite float, including zero, or ``None`` when unavailable."""

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _positive_mapping(raw: Any) -> Optional[dict[str, float]]:
    if not isinstance(raw, Mapping):
        return None
    values = {
        "x": _positive_float(raw.get("x")),
        "y": _positive_float(raw.get("y")),
        "angle": _positive_float(raw.get("angle")),
    }
    if any(value is None for value in values.values()):
        return None
    return {key: float(value) for key, value in values.items()}


def _scale_px_per_mm(cfg: Mapping[str, Any]) -> Optional[float]:
    """Read every scale spelling supported by the vision engine.

    This is deliberately local rather than importing the engine's private
    helper.  The facade must remain a safe metadata/validation layer and not
    take a dependency on the live detector implementation.
    """

    for key in (
        "baseplate_px_per_mm",
        "px_per_mm",
        "pixels_per_mm",
        "scale_px_per_mm",
    ):
        value = _positive_float(cfg.get(key))
        if value is not None:
            return value

    for key in (
        "baseplate_mm_per_px",
        "mm_per_px",
        "scale_mm_per_px",
    ):
        value = _positive_float(cfg.get(key))
        if value is not None:
            return 1.0 / value

    scale = cfg.get("baseplate_scale")
    if isinstance(scale, Mapping):
        value = _positive_float(scale.get("px_per_mm"))
        if value is not None:
            return value
        value = _positive_float(scale.get("mm_per_px"))
        if value is not None:
            return 1.0 / value
    return None


def _pair(value: Any) -> Optional[list[float]]:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    first = _number(value[0])
    second = _number(value[1])
    if first is None or second is None:
        return None
    return [first, second]


@dataclass(frozen=True)
class CalibrationAccessPolicy:
    """The deliberate safety boundary for the first QML calibration release."""

    recipe_write_enabled: bool = False
    golden_capture_enabled: bool = False
    detector_tuning_enabled: bool = False
    orientation_change_enabled: bool = False


class CalibrationFacade:
    """Expose calibration facts without granting mutable recipe access.

    ``snapshot`` is suitable for a QML property or model.  ``preview_tolerances``
    validates an operator-entered mm/mm/deg candidate and calculates the pixel
    conversion that *would* be used after an audited save.  Neither method
    writes a file, changes an engine recipe, opens a camera, or changes PLC
    state.
    """

    policy = CalibrationAccessPolicy()

    def __init__(self, recipe_manager: RecipeManager) -> None:
        self._recipe_manager = recipe_manager

    def available_recipes(self) -> list[str]:
        """Return loadable recipe names in the manager's deterministic order."""

        return list(self._recipe_manager.list_recipes())

    def operation_catalog(self) -> list[dict[str, Any]]:
        """Describe exactly which calibration actions the QML release permits."""

        return [
            {
                "id": "refresh_calibration",
                "label": "Refresh recipe facts",
                "mode": "read",
                "available": True,
                "detail": "Reload the approved recipe configuration without changing it.",
            },
            {
                "id": "preview_tolerances",
                "label": "Preview tolerance conversion",
                "mode": "validate",
                "available": True,
                "detail": "Validate mm / mm / deg limits and show the resulting pixel values without saving.",
            },
            {
                "id": "capture_golden",
                "label": "Capture golden reference",
                "mode": "write",
                "available": False,
                "detail": "Blocked until the reviewed capture, approval, and audit workflow is ported.",
            },
            {
                "id": "commit_recipe_calibration",
                "label": "Commit recipe calibration",
                "mode": "write",
                "available": False,
                "detail": "Blocked: the QML release never writes golden_config.json directly.",
            },
            {
                "id": "tune_detector",
                "label": "Change detector tuning",
                "mode": "write",
                "available": False,
                "detail": "Blocked until detector changes have revision history and approval controls.",
            },
            {
                "id": "change_orientation_rule",
                "label": "Change baseplate orientation rule",
                "mode": "write",
                "available": False,
                "detail": "Blocked until the orientation acceptance rule has a validated production workflow.",
            },
        ]

    def snapshot(self, recipe_name: str, *, config_name: Optional[str] = None) -> dict[str, Any]:
        """Return a QML-friendly, read-only calibration snapshot.

        A loading error is represented in the returned value instead of being
        raised into QML.  ``recipe`` is never mutated, and file-system paths
        are intentionally omitted from the public snapshot.
        """

        name = str(recipe_name or "").strip()
        if not name:
            return self._unavailable_snapshot("No recipe selected")

        try:
            recipe = self._recipe_manager.load(name, config_name=config_name)
        except Exception as exc:
            return self._unavailable_snapshot(f"Recipe load failed: {exc}", recipe=name)
        return self._snapshot_from_recipe(recipe)

    def snapshot_from_loaded_recipe(self, recipe: Optional[Recipe]) -> dict[str, Any]:
        """Describe an already-loaded engine recipe without reading files again.

        The controller can use this when Auto Mode has a validated active
        ``Recipe`` instance.  It is still read-only: the recipe configuration is
        copied into QML-friendly values rather than returned to the caller.
        """

        if recipe is None:
            return self._unavailable_snapshot("No recipe loaded")
        return self._snapshot_from_recipe(recipe)

    def preview_tolerances(
        self,
        recipe_name: str,
        *,
        x_mm: Any,
        y_mm: Any,
        angle_deg: Any,
        config_name: Optional[str] = None,
    ) -> dict[str, Any]:
        """Validate a proposed physical tolerance set without persisting it.

        The old calibration page uses the same workstation limits: 0--100 mm
        for X/Y and 0--180 degrees for angle.  Pixel values are informative;
        this method never creates a ``tolerance_px`` cache or updates a recipe.
        """

        x_value = _positive_float(x_mm)
        y_value = _positive_float(y_mm)
        angle_value = _positive_float(angle_deg)
        errors: list[str] = []
        if x_value is None or x_value > _TOLERANCE_MAX_MM:
            errors.append("X tolerance must be greater than 0 and no more than 100 mm")
        if y_value is None or y_value > _TOLERANCE_MAX_MM:
            errors.append("Y tolerance must be greater than 0 and no more than 100 mm")
        if angle_value is None or angle_value > _TOLERANCE_MAX_DEG:
            errors.append("Angle tolerance must be greater than 0 and no more than 180 deg")

        snapshot = self.snapshot(recipe_name, config_name=config_name)
        scale = _positive_float(snapshot.get("baseplate", {}).get("pxPerMm"))
        values = {
            "xMm": x_value,
            "yMm": y_value,
            "angleDeg": angle_value,
        }
        if errors:
            return {
                "valid": False,
                "wouldWrite": False,
                "values": values,
                "pixelEquivalent": {"xPx": None, "yPx": None, "angleDeg": angle_value},
                "scalePxPerMm": scale,
                "message": "; ".join(errors),
                "errors": errors,
            }

        if scale is None:
            return {
                "valid": True,
                "wouldWrite": False,
                "values": values,
                "pixelEquivalent": {"xPx": None, "yPx": None, "angleDeg": angle_value},
                "scalePxPerMm": None,
                "message": "Valid physical limits. Capture a calibrated baseplate scale before pixel conversion is available.",
                "errors": [],
            }

        return {
            "valid": True,
            "wouldWrite": False,
            "values": values,
            "pixelEquivalent": {
                "xPx": float(x_value * scale),
                "yPx": float(y_value * scale),
                "angleDeg": angle_value,
            },
            "scalePxPerMm": scale,
            "message": "Valid physical limits. Review only; no recipe file was changed.",
            "errors": [],
        }

    def _snapshot_from_recipe(self, recipe: Recipe) -> dict[str, Any]:
        cfg = recipe.cfg if isinstance(recipe.cfg, Mapping) else {}
        scale = _scale_px_per_mm(cfg)
        physical = _positive_mapping(cfg.get("tolerance_mm"))
        legacy_pixels = _positive_mapping(cfg.get("tolerance_px"))
        tolerance = self._tolerance_snapshot(physical, legacy_pixels, scale)
        expected = self._reference_snapshot(cfg)
        width_mm, height_mm = self._baseplate_dimensions(cfg)
        golden = recipe.golden_bgr
        image_width = int(golden.shape[1]) if getattr(golden, "ndim", 0) >= 2 else None
        image_height = int(golden.shape[0]) if getattr(golden, "ndim", 0) >= 2 else None

        return {
            "available": True,
            "readOnly": True,
            "recipe": recipe.name,
            "configuration": recipe.config_name,
            "layout": "legacy_nested" if recipe.is_legacy else "flat",
            "message": "Approved calibration loaded. QML access is read-only.",
            "golden": {
                "available": bool(recipe.golden_image_path),
                "imageWidthPx": image_width,
                "imageHeightPx": image_height,
            },
            "baseplate": {
                "widthMm": width_mm,
                "heightMm": height_mm,
                "pxPerMm": scale,
                "mmPerPx": None if scale is None else float(1.0 / scale),
                "scaleReady": scale is not None,
            },
            "tolerances": tolerance,
            "reference": expected,
            "orientation": {
                "configured": False,
                "inspectionEnforced": False,
                "message": "Baseplate upside-down detection is not yet an approved production rule.",
            },
            "operations": self.operation_catalog(),
        }

    def _tolerance_snapshot(
        self,
        physical: Optional[dict[str, float]],
        legacy_pixels: Optional[dict[str, float]],
        scale: Optional[float],
    ) -> dict[str, Any]:
        if physical is not None:
            px_x = None if scale is None else float(physical["x"] * scale)
            px_y = None if scale is None else float(physical["y"] * scale)
            return {
                "source": "physical_mm",
                "configured": True,
                "inspectionReady": scale is not None,
                "state": "active" if scale is not None else "needs_scale",
                "message": (
                    "Recipe limits are active in mm / mm / deg."
                    if scale is not None
                    else "Physical limits are saved, but a calibrated baseplate scale is required before inspection can compare them."
                ),
                "xMm": physical["x"],
                "yMm": physical["y"],
                "angleDeg": physical["angle"],
                "xPx": px_x,
                "yPx": px_y,
                "legacyXPx": None if legacy_pixels is None else legacy_pixels["x"],
                "legacyYPx": None if legacy_pixels is None else legacy_pixels["y"],
                "legacyAngleDeg": None if legacy_pixels is None else legacy_pixels["angle"],
            }

        if legacy_pixels is not None:
            return {
                "source": "legacy_pixel_only",
                "configured": False,
                "inspectionReady": True,
                "state": "migration_required",
                "message": "This legacy recipe still uses pixel-only limits. Re-enter approved mm / mm / deg limits during a reviewed calibration.",
                "xMm": None if scale is None else float(legacy_pixels["x"] / scale),
                "yMm": None if scale is None else float(legacy_pixels["y"] / scale),
                "angleDeg": legacy_pixels["angle"],
                "xPx": legacy_pixels["x"],
                "yPx": legacy_pixels["y"],
                "legacyXPx": legacy_pixels["x"],
                "legacyYPx": legacy_pixels["y"],
                "legacyAngleDeg": legacy_pixels["angle"],
            }

        return {
            "source": "missing",
            "configured": False,
            "inspectionReady": False,
            "state": "required",
            "message": "Enter all three approved recipe limits before PASS / FAIL is enabled.",
            "xMm": None,
            "yMm": None,
            "angleDeg": None,
            "xPx": None,
            "yPx": None,
            "legacyXPx": None,
            "legacyYPx": None,
            "legacyAngleDeg": None,
        }

    def _reference_snapshot(self, cfg: Mapping[str, Any]) -> dict[str, Any]:
        notch = cfg.get("expected_notch_frame")
        if isinstance(notch, Mapping):
            x = _number(notch.get("frame_dx", notch.get("dx")))
            y = _number(notch.get("frame_dy", notch.get("dy")))
            angle = _number(notch.get("relative_angle"))
            if x is not None and y is not None and angle is not None:
                return {
                    "available": True,
                    "model": "notch_frame",
                    "xPx": x,
                    "yPx": y,
                    "angleDeg": angle,
                    "captureSource": str(notch.get("capture_source", "saved_notch_frame")),
                }

        center = _pair(cfg.get("expected_center"))
        angle = _number(cfg.get("expected_angle"))
        if center is not None and angle is not None:
            return {
                "available": True,
                "model": "baseplate_roi_fallback",
                "xPx": center[0],
                "yPx": center[1],
                "angleDeg": angle,
                "captureSource": "saved_expected_center",
            }
        return {
            "available": False,
            "model": "missing",
            "xPx": None,
            "yPx": None,
            "angleDeg": None,
            "captureSource": "",
        }

    @staticmethod
    def _baseplate_dimensions(cfg: Mapping[str, Any]) -> tuple[Optional[float], Optional[float]]:
        dimensions = cfg.get("baseplate_dimensions_mm")
        if isinstance(dimensions, Mapping):
            width = _positive_float(dimensions.get("width", dimensions.get("w")))
            height = _positive_float(dimensions.get("height", dimensions.get("h")))
            if width is not None and height is not None:
                return width, height
        return _positive_float(cfg.get("baseplate_width_mm")), _positive_float(cfg.get("baseplate_height_mm"))

    @staticmethod
    def _unavailable_snapshot(message: str, *, recipe: str = "") -> dict[str, Any]:
        return {
            "available": False,
            "readOnly": True,
            "recipe": recipe,
            "configuration": "",
            "layout": "",
            "message": message,
            "golden": {"available": False, "imageWidthPx": None, "imageHeightPx": None},
            "baseplate": {
                "widthMm": None,
                "heightMm": None,
                "pxPerMm": None,
                "mmPerPx": None,
                "scaleReady": False,
            },
            "tolerances": {
                "source": "missing",
                "configured": False,
                "inspectionReady": False,
                "state": "unavailable",
                "message": message,
                "xMm": None,
                "yMm": None,
                "angleDeg": None,
                "xPx": None,
                "yPx": None,
                "legacyXPx": None,
                "legacyYPx": None,
                "legacyAngleDeg": None,
            },
            "reference": {
                "available": False,
                "model": "missing",
                "xPx": None,
                "yPx": None,
                "angleDeg": None,
                "captureSource": "",
            },
            "orientation": {
                "configured": False,
                "inspectionEnforced": False,
                "message": "Baseplate upside-down detection is not yet an approved production rule.",
            },
            "operations": [],
        }
