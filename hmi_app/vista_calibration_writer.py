"""Audited persistence of approved per-recipe physical tolerances.

The QML calibration migration must not be able to change detector tuning or a
golden image.  This service is deliberately narrower: it can only update the
three operator-entered limits in ``golden_config.json`` and their compatibility
pixel cache.  Every successful write has a pre-change backup and a durable
audit record in the workstation data directory.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Any, Mapping, Optional
from uuid import uuid4

from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_metadata import workstation_data_directory


_MAX_TOLERANCE_MM = 100.0
_MAX_TOLERANCE_DEG = 180.0
_AUDIT_DIRECTORY_NAME = "calibration_audit"


def _finite_positive(value: Any) -> Optional[float]:
    """Return a finite positive number, without treating booleans as limits."""

    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return float(parsed) if math.isfinite(parsed) and parsed > 0.0 else None


def _validated_limits(x_mm: Any, y_mm: Any, angle_deg: Any) -> tuple[Optional[dict[str, float]], tuple[str, ...]]:
    values = {
        "x": _finite_positive(x_mm),
        "y": _finite_positive(y_mm),
        "angle": _finite_positive(angle_deg),
    }
    errors: list[str] = []
    if values["x"] is None or values["x"] > _MAX_TOLERANCE_MM:
        errors.append("X tolerance must be greater than 0 and no more than 100 mm")
    if values["y"] is None or values["y"] > _MAX_TOLERANCE_MM:
        errors.append("Y tolerance must be greater than 0 and no more than 100 mm")
    if values["angle"] is None or values["angle"] > _MAX_TOLERANCE_DEG:
        errors.append("Angle tolerance must be greater than 0 and no more than 180 deg")
    if errors:
        return None, tuple(errors)
    return {key: float(value) for key, value in values.items() if value is not None}, ()


def _scale_px_per_mm(config: Mapping[str, Any]) -> Optional[float]:
    """Read the calibrated scale spellings supported by the vision engine."""

    for key in (
        "baseplate_px_per_mm",
        "px_per_mm",
        "pixels_per_mm",
        "scale_px_per_mm",
    ):
        value = _finite_positive(config.get(key))
        if value is not None:
            return value

    for key in (
        "baseplate_mm_per_px",
        "mm_per_px",
        "scale_mm_per_px",
    ):
        value = _finite_positive(config.get(key))
        if value is not None:
            return 1.0 / value

    nested = config.get("baseplate_scale")
    if isinstance(nested, Mapping):
        value = _finite_positive(nested.get("px_per_mm"))
        if value is not None:
            return value
        value = _finite_positive(nested.get("mm_per_px"))
        if value is not None:
            return 1.0 / value
    return None


def _safe_component(value: str) -> str:
    """Make a recipe/config name safe for an audit-directory component."""

    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    return cleaned.strip("._") or "recipe"


def _json_bytes(payload: Mapping[str, Any]) -> bytes:
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _atomic_write_bytes(path: Path, content: bytes, *, mode: Optional[int] = None) -> None:
    """Durably replace one file without exposing a partially written JSON file."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
        if mode is not None:
            os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass


@dataclass(frozen=True)
class ToleranceSaveResult:
    """A QML-friendly account of an attempted tolerance update."""

    saved: bool
    message: str
    recipe: str
    configuration: str
    values_mm: Optional[dict[str, float]] = None
    values_px: Optional[dict[str, float]] = None
    scale_px_per_mm: Optional[float] = None
    configuration_path: Optional[str] = None
    backup_path: Optional[str] = None
    audit_path: Optional[str] = None
    audit_complete: bool = False
    errors: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """Return scalar/list/dict values that can be published to QML directly."""

        return {
            "saved": self.saved,
            "message": self.message,
            "recipe": self.recipe,
            "configuration": self.configuration,
            "valuesMm": None if self.values_mm is None else dict(self.values_mm),
            "valuesPx": None if self.values_px is None else dict(self.values_px),
            "scalePxPerMm": self.scale_px_per_mm,
            "configurationPath": self.configuration_path,
            "backupPath": self.backup_path,
            "auditPath": self.audit_path,
            "auditComplete": self.audit_complete,
            "errors": list(self.errors),
        }


class CalibrationToleranceWriter:
    """Safely save mm/mm/deg recipe tolerances after an explicit UI approval.

    The caller owns the operator confirmation and the Auto Mode interlock.  A
    call to :meth:`save_tolerances` itself never changes a golden image, scale,
    detector parameter, or orientation rule.  It refuses to write when a
    calibrated pixels-per-millimetre scale is absent because a consistent
    ``tolerance_px`` cache cannot then be generated.
    """

    def __init__(self, recipe_manager: RecipeManager, *, data_directory: Optional[Path] = None) -> None:
        self._recipe_manager = recipe_manager
        self._data_directory = Path(data_directory) if data_directory is not None else workstation_data_directory()

    def save_tolerances(
        self,
        recipe_name: str,
        *,
        x_mm: Any,
        y_mm: Any,
        angle_deg: Any,
        config_name: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> ToleranceSaveResult:
        """Validate, back up, and atomically save a recipe's physical limits.

        ``tolerance_mm`` always contains ``x``, ``y``, and ``angle``.  The
        legacy-compatible ``tolerance_px`` has X/Y converted from the saved
        recipe scale and preserves the angle in degrees.  Invalid input, a
        missing scale, or an unsafe/unloadable recipe produces a non-writing
        result rather than a partial update.
        """

        name = str(recipe_name or "").strip()
        limits_mm, validation_errors = _validated_limits(x_mm, y_mm, angle_deg)
        if not name:
            return self._failure("", "", "Select a recipe before saving tolerances", ("No recipe selected",))
        if limits_mm is None:
            return self._failure(name, str(config_name or ""), "Tolerance values were not saved", validation_errors)

        try:
            recipe = self._recipe_manager.load(name, config_name=config_name)
        except Exception as exc:
            return self._failure(
                name,
                str(config_name or ""),
                "Tolerance values were not saved because the recipe could not be loaded",
                (str(exc),),
            )

        try:
            config_path = self._safe_config_path(recipe.config_path)
            original_bytes = config_path.read_bytes()
            original_config = json.loads(original_bytes.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            return self._failure(
                recipe.name,
                recipe.config_name,
                "Tolerance values were not saved because the recipe configuration is unavailable",
                (str(exc),),
                configuration_path=recipe.config_path,
            )

        if not isinstance(original_config, dict):
            return self._failure(
                recipe.name,
                recipe.config_name,
                "Tolerance values were not saved because golden_config.json must contain an object",
                ("Configuration root is not a JSON object",),
                configuration_path=str(config_path),
            )

        scale = _scale_px_per_mm(original_config)
        if scale is None:
            return self._failure(
                recipe.name,
                recipe.config_name,
                "Tolerance values were not saved because this recipe has no calibrated pixel scale",
                ("A positive px/mm or mm/px calibration scale is required",),
                values_mm=limits_mm,
                configuration_path=str(config_path),
            )

        limits_px = {
            "x": float(limits_mm["x"] * scale),
            "y": float(limits_mm["y"] * scale),
            "angle": float(limits_mm["angle"]),
        }
        # A JSON round-trip copies nested data rather than mutating the object
        # returned by RecipeManager.  Only these two explicit fields change.
        updated_config = json.loads(json.dumps(original_config))
        updated_config["tolerance_mm"] = dict(limits_mm)
        updated_config["tolerance_px"] = dict(limits_px)
        updated_bytes = _json_bytes(updated_config)

        change_id = uuid4().hex
        created_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        audit_dir = self._data_directory / _AUDIT_DIRECTORY_NAME
        backup_dir = audit_dir / "backups" / _safe_component(recipe.name)
        record_dir = audit_dir / "records"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = backup_dir / f"{stamp}_{change_id}_golden_config.json"
        audit_path = record_dir / f"{stamp}_{change_id}.json"
        actor_name = str(actor or os.environ.get("USERNAME") or os.environ.get("USER") or "unknown").strip() or "unknown"

        audit_record: dict[str, Any] = {
            "schemaVersion": 1,
            "changeId": change_id,
            "createdAtUtc": created_at,
            "state": "prepared",
            "actor": actor_name,
            "recipe": recipe.name,
            "configuration": recipe.config_name,
            "configurationPath": str(config_path),
            "backupPath": str(backup_path),
            "scalePxPerMm": scale,
            "before": {
                "toleranceMm": original_config.get("tolerance_mm"),
                "tolerancePx": original_config.get("tolerance_px"),
                "sha256": hashlib.sha256(original_bytes).hexdigest(),
            },
            "after": {
                "toleranceMm": dict(limits_mm),
                "tolerancePx": dict(limits_px),
                "sha256": hashlib.sha256(updated_bytes).hexdigest(),
            },
        }

        try:
            # Establish recovery material and a prepared audit record before
            # replacing the production configuration.
            _atomic_write_bytes(backup_path, original_bytes)
            _atomic_write_bytes(audit_path, _json_bytes(audit_record))
        except OSError as exc:
            return self._failure(
                recipe.name,
                recipe.config_name,
                "Tolerance values were not saved because the backup or audit record could not be created",
                (str(exc),),
                values_mm=limits_mm,
                values_px=limits_px,
                scale_px_per_mm=scale,
                configuration_path=str(config_path),
                backup_path=str(backup_path) if backup_path.exists() else None,
                audit_path=str(audit_path) if audit_path.exists() else None,
            )

        try:
            original_mode = stat.S_IMODE(config_path.stat().st_mode)
            _atomic_write_bytes(config_path, updated_bytes, mode=original_mode)
        except OSError as exc:
            audit_record["state"] = "commit_failed"
            audit_record["failure"] = str(exc)
            try:
                _atomic_write_bytes(audit_path, _json_bytes(audit_record))
            except OSError:
                pass
            return self._failure(
                recipe.name,
                recipe.config_name,
                "Tolerance values were not saved because golden_config.json could not be atomically replaced",
                (str(exc),),
                values_mm=limits_mm,
                values_px=limits_px,
                scale_px_per_mm=scale,
                configuration_path=str(config_path),
                backup_path=str(backup_path),
                audit_path=str(audit_path),
            )

        audit_record["state"] = "committed"
        audit_record["committedAtUtc"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        try:
            _atomic_write_bytes(audit_path, _json_bytes(audit_record))
        except OSError as exc:
            # The original backup and prepared record still make this outcome
            # recoverable; do not hide a post-commit audit failure from QML.
            return ToleranceSaveResult(
                saved=True,
                message="Tolerances were saved, but the audit completion record could not be updated",
                recipe=recipe.name,
                configuration=recipe.config_name,
                values_mm=limits_mm,
                values_px=limits_px,
                scale_px_per_mm=scale,
                configuration_path=str(config_path),
                backup_path=str(backup_path),
                audit_path=str(audit_path),
                audit_complete=False,
                errors=(str(exc),),
            )

        return ToleranceSaveResult(
            saved=True,
            message="Approved recipe tolerances were saved with backup and audit record",
            recipe=recipe.name,
            configuration=recipe.config_name,
            values_mm=limits_mm,
            values_px=limits_px,
            scale_px_per_mm=scale,
            configuration_path=str(config_path),
            backup_path=str(backup_path),
            audit_path=str(audit_path),
            audit_complete=True,
        )

    def _safe_config_path(self, config_path: str) -> Path:
        """Reject paths outside the configured recipe root before writing."""

        root = Path(self._recipe_manager.recipes_root).resolve()
        candidate = Path(config_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError("Resolved recipe configuration is outside the recipes directory") from exc
        if candidate.name != "golden_config.json":
            raise ValueError("Only golden_config.json may be changed by the tolerance writer")
        return candidate

    @staticmethod
    def _failure(
        recipe: str,
        configuration: str,
        message: str,
        errors: tuple[str, ...],
        *,
        values_mm: Optional[dict[str, float]] = None,
        values_px: Optional[dict[str, float]] = None,
        scale_px_per_mm: Optional[float] = None,
        configuration_path: Optional[str] = None,
        backup_path: Optional[str] = None,
        audit_path: Optional[str] = None,
    ) -> ToleranceSaveResult:
        return ToleranceSaveResult(
            saved=False,
            message=message,
            recipe=recipe,
            configuration=configuration,
            values_mm=values_mm,
            values_px=values_px,
            scale_px_per_mm=scale_px_per_mm,
            configuration_path=configuration_path,
            backup_path=backup_path,
            audit_path=audit_path,
            errors=errors,
        )
