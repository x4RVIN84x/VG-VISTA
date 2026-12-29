"""Controlled golden capture, recipe finalisation, and recipe retirement.

The QML layer never writes production files itself.  This service keeps the
three operator actions small, auditable, and contained under the recipes root.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
from typing import Any, Mapping, Optional
from uuid import uuid4

import cv2

from hmi_app.core.models import Recipe
from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_recipe_creation import RecipeCreationService


@dataclass(frozen=True)
class RecipeLifecycleResult:
    succeeded: bool
    recipe: str
    message: str
    state: str = ""
    errors: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "succeeded": self.succeeded,
            "recipe": self.recipe,
            "message": self.message,
            "state": self.state,
            "errors": list(self.errors),
        }


class RecipeLifecycleService:
    """Perform the write actions that complete or retire a recipe safely."""

    def __init__(self, recipe_manager: RecipeManager, *, data_directory: Path) -> None:
        self._recipe_manager = recipe_manager
        self._data_directory = Path(data_directory)

    def save_processing(self, recipe: Recipe, changes: Mapping[str, float]) -> dict[str, Any]:
        """Merge only tuning keys into the on-disk config, leaving geometry and limits intact."""

        root = Path(self._recipe_manager.recipes_root).resolve()
        directory = Path(recipe.recipe_dir).resolve()
        config_path = Path(recipe.config_path).resolve()
        if directory.parent != root or directory not in config_path.parents or config_path.name != "golden_config.json":
            raise ValueError("Processing settings must be saved inside the selected recipe")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("Recipe configuration must be a JSON object")
        config.update(changes)
        self._backup_config(recipe.name, config_path)
        self._atomic_write(config_path, self._json_bytes(config))
        return config

    def capture_golden(self, recipe_name: Any, frame: Any, output: Any, source_config: Mapping[str, Any]) -> RecipeLifecycleResult:
        """Save a reviewed live frame and its measured reference geometry."""

        name, config_path = self._config_path(recipe_name)
        if config_path is None:
            return self._failure(name, "Golden capture was not saved", "Select a valid recipe setup first")
        if frame is None or getattr(frame, "size", 0) == 0:
            return self._failure(name, "Golden capture was not saved", "The shared camera has not supplied a frame yet")
        if output is None or getattr(output, "center_rel", None) is None or getattr(output, "angle", None) is None:
            return self._failure(name, "Golden capture needs a stable baseplate reading", "Place a correctly installed baseplate in the live view and try again")

        stab = getattr(output, "stab_info", None)
        roi = getattr(output, "roi_live", None)
        if not isinstance(stab, Mapping) or roi is None:
            return self._failure(name, "Golden capture needs live stabilizer geometry", "Wait for fitted notch lines to settle and try again")
        if not bool(stab.get("baseplate_fresh")) or bool(stab.get("baseplate_held")):
            return self._failure(name, "Golden capture needs a fresh baseplate reading", "A retained detection cannot be saved as a golden reference")
        if not bool(stab.get("measurement_datum_valid")):
            return self._failure(name, "Golden capture needs a valid current notch datum", "Fit the visible notch boundaries before capturing")
        notch_frame = self._notch_frame(stab)
        if notch_frame is None:
            return self._failure(name, "Golden capture needs fitted notch lines", "Wait until the fitted notch lines are visible before capturing")

        try:
            existing_config = json.loads(config_path.read_text(encoding="utf-8"))
            existing_limits = existing_config.get("tolerance_mm") if isinstance(existing_config, Mapping) else None
            preserve_limits = isinstance(existing_limits, Mapping) and all(
                self._positive(existing_limits.get(key)) for key in ("x", "y", "angle")
            )
            config = json.loads(json.dumps(dict(source_config)))
            rx, ry, _rw, _rh = map(float, roi)
            center_rel = getattr(output, "center_rel")
            center_abs = (rx + float(center_rel[0]), ry + float(center_rel[1]))
            local = self._point_to_frame(center_abs, notch_frame)
            if local is None:
                raise ValueError("baseplate centre could not be projected into the notch frame")
            notch_angle = self._frame_angle(notch_frame)
            relative_angle = self._angle_difference(float(getattr(output, "angle")), notch_angle)
        except (TypeError, ValueError, KeyError) as exc:
            return self._failure(name, "Golden capture was not saved", str(exc))

        config["golden_image_path"] = "golden.png"
        config["recipe_name"] = name
        # A recapture is an adjustment to an existing recipe, so keep its
        # approved limits. A brand-new staged recipe still starts without
        # limits and never inherits them from the source geometry recipe.
        if preserve_limits:
            config["tolerance_mm"] = {
                key: float(existing_limits[key]) for key in ("x", "y", "angle")
            }
        else:
            config.pop("tolerance_mm", None)
            config.pop("tolerance_px", None)
        config["expected_notch_frame"] = {
            "coord_model": "bottom_mid_local_frame_abs",
            "capture_source": "vg_vista_live_capture",
            "dx": float(local[0]),
            "dy": float(local[1]),
            "frame_dx": float(local[0]),
            "frame_dy": float(local[1]),
            "sidewall_dx": float(local[0]),
            "sidewall_dy": float(local[1]),
            "relative_angle": float(relative_angle),
            "notch_angle": float(notch_angle),
            "baseplate_center_abs": [float(center_abs[0]), float(center_abs[1])],
            "live_roi_at_capture": [int(round(value)) for value in roi],
        }
        config["expected_center"] = [float(center_rel[0]), float(center_rel[1])]
        config["expected_angle"] = float(getattr(output, "angle"))
        if all(key in notch_frame for key in ("left_line", "right_line", "bottom_line")):
            config["inner_border_lines"] = {
                name: [float(value) for value in notch_frame[key]]
                for name, key in (
                    ("left", "left_line"), ("right", "right_line"),
                    ("bottom", "bottom_line"),
                )
            }
        config["baseplate_roi"] = [int(round(value)) for value in roi]
        config["roi"] = list(config["baseplate_roi"])
        config.setdefault("registration_roi", list(config["baseplate_roi"]))
        self._copy_live_scale(config, stab)
        config["setup_required"] = True
        config["setup_state"] = "GOLDEN_CAPTURED"
        config["production_ready"] = False
        config["golden_capture"] = {
            "captured_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "source": "shared_camera",
        }

        encoded_ok, encoded = cv2.imencode(".png", frame)
        if not encoded_ok:
            return self._failure(name, "Golden capture was not saved", "The live image could not be encoded as PNG")
        try:
            self._backup_config(name, config_path)
            self._atomic_write(config_path.parent / "golden.png", bytes(encoded))
            self._atomic_write(config_path, self._json_bytes(config))
        except OSError as exc:
            return self._failure(name, "Golden capture could not be written", str(exc))
        message = (
            "Golden reference captured. Existing tolerances were preserved; review and finalize this recipe."
            if preserve_limits
            else "Golden reference captured. Set the three tolerances, then finalize this recipe."
        )
        return RecipeLifecycleResult(True, name, message, "GOLDEN_CAPTURED")

    def finalize(self, recipe_name: Any) -> RecipeLifecycleResult:
        """Mark a captured, scaled, tolerance-complete recipe ready for Auto."""

        name, config_path = self._config_path(recipe_name)
        if config_path is None:
            return self._failure(name, "Recipe was not finalized", "Select a valid recipe setup first")
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return self._failure(name, "Recipe was not finalized", str(exc))
        golden_path = config_path.parent / "golden.png"
        limits = config.get("tolerance_mm") if isinstance(config, Mapping) else None
        scale = self._positive_scale(config)
        required_limits = isinstance(limits, Mapping) and all(self._positive(limits.get(key)) for key in ("x", "y", "angle"))
        if not golden_path.is_file():
            return self._failure(name, "Recipe needs a golden reference before finalizing", "Capture Golden first")
        if not isinstance(config.get("expected_notch_frame"), Mapping):
            return self._failure(name, "Recipe needs stable fitted-notch geometry", "Capture Golden again with the fitted notch lines visible")
        if scale is None:
            return self._failure(name, "Recipe needs a calibrated baseplate scale", "Capture Golden again with a detectable baseplate")
        if not required_limits:
            return self._failure(name, "Recipe needs X, Y, and angle tolerances", "Save all three limits before finalizing")
        config["setup_required"] = False
        config["setup_state"] = "READY"
        config["production_ready"] = True
        config["finalized_at_utc"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        try:
            self._backup_config(name, config_path)
            self._atomic_write(config_path, self._json_bytes(config))
        except OSError as exc:
            return self._failure(name, "Recipe was not finalized", str(exc))
        return RecipeLifecycleResult(True, name, "Recipe finalized. It is now available for Auto Inspection.", "READY")

    def retire(self, recipe_name: Any) -> RecipeLifecycleResult:
        """Move a recipe out of production, preserving a recoverable copy."""

        name, config_path = self._config_path(recipe_name)
        if config_path is None:
            return self._failure(name, "Recipe was not removed", "Select a valid recipe first")
        source = config_path.parent
        archive_root = self._data_directory / "retired_recipes"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = archive_root / f"{name}_{stamp}_{uuid4().hex[:8]}"
        try:
            archive_root.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
        except (OSError, shutil.Error) as exc:
            return self._failure(name, "Recipe was not removed", str(exc))
        return RecipeLifecycleResult(True, name, "Recipe removed from the active list and retained in this workstation's archive.", "RETIRED")

    def _config_path(self, recipe_name: Any) -> tuple[str, Optional[Path]]:
        name, errors = RecipeCreationService.validate_name(recipe_name)
        if errors:
            return name, None
        try:
            root = Path(self._recipe_manager.recipes_root).resolve()
            candidate = (root / name).resolve()
            candidate.relative_to(root)
        except (OSError, ValueError):
            return name, None
        path = candidate / "golden_config.json"
        return name, path if path.is_file() else None

    def _backup_config(self, recipe: str, config_path: Path) -> None:
        if not config_path.is_file():
            return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = self._data_directory / "calibration_audit" / "lifecycle_backups" / recipe / f"{stamp}_{uuid4().hex}_golden_config.json"
        self._atomic_write(backup, config_path.read_bytes())

    @staticmethod
    def _json_bytes(payload: Mapping[str, Any]) -> bytes:
        return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            with temporary.open("xb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _positive(value: Any) -> bool:
        try:
            return float(value) > 0.0
        except (TypeError, ValueError):
            return False

    @classmethod
    def _positive_scale(cls, config: Mapping[str, Any]) -> Optional[float]:
        for key in ("px_per_mm", "baseplate_px_per_mm"):
            if cls._positive(config.get(key)):
                return float(config[key])
        if cls._positive(config.get("mm_per_px")):
            return 1.0 / float(config["mm_per_px"])
        scale = config.get("baseplate_scale")
        if isinstance(scale, Mapping) and cls._positive(scale.get("px_per_mm")):
            return float(scale["px_per_mm"])
        return None

    @classmethod
    def _copy_live_scale(cls, config: dict[str, Any], stab: Mapping[str, Any]) -> None:
        candidate = stab.get("baseplate_scale_frame")
        if not isinstance(candidate, Mapping):
            candidate = {"px_per_mm": stab.get("baseplate_px_per_mm_frame")}
        scale = cls._positive_scale(candidate)
        if scale is None:
            return
        config["px_per_mm"] = scale
        config["baseplate_px_per_mm"] = scale
        config["mm_per_px"] = 1.0 / scale
        scale_data = dict(candidate)
        scale_data["px_per_mm"] = scale
        scale_data["mm_per_px"] = 1.0 / scale
        config["baseplate_scale"] = scale_data
        limits = config.get("tolerance_mm")
        if isinstance(limits, Mapping) and all(cls._positive(limits.get(key)) for key in ("x", "y", "angle")):
            config["tolerance_px"] = {"x": float(limits["x"]) * scale, "y": float(limits["y"]) * scale, "angle": float(limits["angle"])}

    @staticmethod
    def _notch_frame(stab: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
        for key in ("current_notch_frame", "notch_frame", "notch_frame_runtime", "current_bottom_frame"):
            candidate = stab.get(key)
            if isinstance(candidate, Mapping) and all(key in candidate for key in ("origin", "x_axis", "y_axis")):
                return candidate
        for debug_key in ("current_dark_debug", "solid_edge_debug", "current_lines_debug", "legacy_lines_debug"):
            debug = stab.get(debug_key)
            if isinstance(debug, Mapping) and bool(debug.get("ok")):
                nested = RecipeLifecycleService._notch_frame(debug)
                if nested is not None:
                    return nested
        return None

    @staticmethod
    def _point_to_frame(point: tuple[float, float], frame: Mapping[str, Any]) -> Optional[tuple[float, float]]:
        try:
            origin = frame["origin"]
            x_axis = frame["x_axis"]
            y_axis = frame["y_axis"]
            dx, dy = float(point[0]) - float(origin[0]), float(point[1]) - float(origin[1])
            determinant = float(x_axis[0]) * float(y_axis[1]) - float(x_axis[1]) * float(y_axis[0])
            if abs(determinant) < 1e-8:
                return None
            return ((dx * float(y_axis[1]) - dy * float(y_axis[0])) / determinant,
                    (float(x_axis[0]) * dy - float(x_axis[1]) * dx) / determinant)
        except (KeyError, TypeError, ValueError, IndexError):
            return None

    @staticmethod
    def _frame_angle(frame: Mapping[str, Any]) -> float:
        import math
        axis = frame["x_axis"]
        return math.degrees(math.atan2(float(axis[1]), float(axis[0])))

    @staticmethod
    def _angle_difference(first: float, second: float) -> float:
        difference = first - second
        while difference > 180.0:
            difference -= 360.0
        while difference < -180.0:
            difference += 360.0
        return difference

    @staticmethod
    def _failure(recipe: str, message: str, error: str) -> RecipeLifecycleResult:
        return RecipeLifecycleResult(False, recipe, message, errors=(error,))
