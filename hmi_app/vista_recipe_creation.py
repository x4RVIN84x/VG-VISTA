"""Safe creation of empty VG VISTA recipe workspaces.

The QML application can offer recipe creation before a calibration workflow is
available, but a newly named product must never accidentally behave like an
approved production recipe.  This module creates exactly one new directory and
one explicit ``golden_config.json`` setup template.  It never copies a golden
image, modifies an existing recipe, or creates a recipe that the vision engine
can load as production-ready.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Optional

from hmi_app.core.recipe_manager import RecipeManager


_MAX_RECIPE_NAME_LENGTH = 64
_VALID_RECIPE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$")
_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}
_SETUP_REQUIRED_STATE = "AWAITING_GOLDEN_CAPTURE"


@dataclass(frozen=True)
class RecipeCreationResult:
    """A QML-safe result of one requested recipe creation attempt."""

    created: bool
    recipe: str
    message: str
    recipe_directory: Optional[str] = None
    configuration_path: Optional[str] = None
    setup_required: bool = True
    errors: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """Return only simple values suitable for a QVariant/QML property."""

        return {
            "created": self.created,
            "recipe": self.recipe,
            "message": self.message,
            "recipeDirectory": self.recipe_directory,
            "configurationPath": self.configuration_path,
            "setupRequired": self.setup_required,
            "setupState": _SETUP_REQUIRED_STATE,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class RecipeSetupStatus:
    """Read-only setup state for a recipe listed after an application restart."""

    recipe: str
    exists: bool
    setup_required: bool
    production_ready: bool
    message: str
    configuration_path: Optional[str] = None
    errors: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """Return a QVariant/QML-friendly representation of this status."""

        return {
            "recipe": self.recipe,
            "exists": self.exists,
            "setupRequired": self.setup_required,
            "productionReady": self.production_ready,
            "message": self.message,
            "configurationPath": self.configuration_path,
            "errors": list(self.errors),
        }


class RecipeCreationService:
    """Create a new, intentionally non-production recipe setup workspace.

    The service accepts a :class:`RecipeManager` so a future controller can use
    the same root as its active recipe list.  It uses exclusive creation and a
    case-insensitive collision check because VG VISTA is deployed on Windows.
    A successful result contains no ``golden.png`` and therefore cannot be
    loaded by :meth:`RecipeManager.load` until a reviewed calibration captures
    the golden reference and completes the configuration.
    """

    def __init__(self, recipe_manager: RecipeManager) -> None:
        self._recipe_manager = recipe_manager

    @staticmethod
    def validate_name(recipe_name: Any) -> tuple[str, tuple[str, ...]]:
        """Return a normalized display name and non-writing validation errors."""

        name = str(recipe_name or "").strip()
        errors: list[str] = []
        if not name:
            errors.append("Enter a recipe name")
        elif len(name) > _MAX_RECIPE_NAME_LENGTH:
            errors.append(f"Recipe names are limited to {_MAX_RECIPE_NAME_LENGTH} characters")
        elif name.endswith((".", " ")):
            errors.append("Recipe names cannot end in a period or space")
        elif not _VALID_RECIPE_NAME.fullmatch(name):
            errors.append("Use letters, numbers, spaces, underscores, hyphens, and periods only")
        elif name.upper() in _WINDOWS_RESERVED_NAMES:
            errors.append("That recipe name is reserved by Windows")
        return name, tuple(errors)

    def create(self, recipe_name: Any, *, actor: Optional[str] = None) -> RecipeCreationResult:
        """Create one empty recipe directory and its setup-required template.

        Existing folders are never adopted or modified.  This prevents a
        typo, a race, or a path-like name from overwriting a working product.
        The caller must explicitly run a future reviewed calibration workflow
        before this directory is suitable for Auto Mode.
        """

        name, validation_errors = self.validate_name(recipe_name)
        if validation_errors:
            return self._failure(name, "Recipe was not created", validation_errors)

        try:
            root = self._resolved_root()
        except OSError as exc:
            return self._failure(name, "Recipe was not created because the recipes directory is unavailable", (str(exc),))

        candidate = root / name
        try:
            candidate.relative_to(root)
        except ValueError:
            # This should be impossible after name validation, but retain the
            # containment check as defense in depth if validation changes.
            return self._failure(name, "Recipe was not created", ("Recipe path escapes the recipes directory",))

        collision = self._existing_name_collision(root, name)
        if collision is not None:
            return self._failure(
                name,
                "Recipe was not created because that name is already in use",
                (f"Existing recipe directory: {collision.name}",),
            )

        try:
            # mkdir is exclusive: another process cannot make us overwrite its
            # newly-created recipe between the collision check and config write.
            candidate.mkdir()
        except FileExistsError:
            return self._failure(
                name,
                "Recipe was not created because that name is already in use",
                ("The recipe directory was created by another process",),
            )
        except OSError as exc:
            return self._failure(name, "Recipe was not created", (str(exc),))

        config_path = candidate / "golden_config.json"
        template = self._setup_template(name, actor=actor)
        try:
            self._write_new_config(config_path, template)
        except OSError as exc:
            # The directory was created by this exact call.  Remove it only
            # while it is still empty; never remove any file another process
            # might have placed there.
            try:
                candidate.rmdir()
            except OSError:
                pass
            return self._failure(
                name,
                "Recipe directory was created, but its setup template could not be written",
                (str(exc),),
                recipe_directory=str(candidate),
            )

        return RecipeCreationResult(
            created=True,
            recipe=name,
            message="Recipe workspace created. Capture and approve a golden reference before Auto Mode can use it.",
            recipe_directory=str(candidate),
            configuration_path=str(config_path),
            setup_required=True,
        )

    def setup_status(self, recipe_name: Any) -> RecipeSetupStatus:
        """Read a recipe's explicit setup state without loading a golden image.

        This is useful when the application has restarted: the controller can
        identify an empty recipe in its selection list before it asks the
        normal vision loader to open a golden reference.
        """

        name, validation_errors = self.validate_name(recipe_name)
        if validation_errors:
            return RecipeSetupStatus(
                recipe=name,
                exists=False,
                setup_required=False,
                production_ready=False,
                message="Recipe setup state is unavailable",
                errors=validation_errors,
            )

        try:
            root = Path(self._recipe_manager.recipes_root).expanduser().resolve()
            candidate = (root / name).resolve()
            candidate.relative_to(root)
        except (OSError, ValueError) as exc:
            return RecipeSetupStatus(
                recipe=name,
                exists=False,
                setup_required=False,
                production_ready=False,
                message="Recipe setup state is unavailable",
                errors=(str(exc),),
            )

        config_path = candidate / "golden_config.json"
        if not config_path.is_file():
            return RecipeSetupStatus(
                recipe=name,
                exists=candidate.is_dir(),
                setup_required=False,
                production_ready=False,
                message="No recipe configuration is available",
            )

        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return RecipeSetupStatus(
                recipe=name,
                exists=True,
                setup_required=False,
                production_ready=False,
                message="Recipe configuration could not be read",
                configuration_path=str(config_path),
                errors=(str(exc),),
            )

        if not isinstance(config, dict):
            return RecipeSetupStatus(
                recipe=name,
                exists=True,
                setup_required=False,
                production_ready=False,
                message="Recipe configuration is not an object",
                configuration_path=str(config_path),
                errors=("Configuration root is not a JSON object",),
            )

        setup_required = bool(config.get("setup_required")) or config.get("setup_state") == _SETUP_REQUIRED_STATE
        production_ready = bool(config.get("production_ready")) and not setup_required
        return RecipeSetupStatus(
            recipe=name,
            exists=True,
            setup_required=setup_required,
            production_ready=production_ready,
            message=(
                "Golden capture and calibration are still required"
                if setup_required
                else "Recipe configuration does not declare a setup-required state"
            ),
            configuration_path=str(config_path),
        )

    def _resolved_root(self) -> Path:
        root = Path(self._recipe_manager.recipes_root).expanduser()
        root.mkdir(parents=True, exist_ok=True)
        if not root.is_dir():
            raise OSError(f"Recipes root is not a directory: {root}")
        return root.resolve()

    @staticmethod
    def _existing_name_collision(root: Path, name: str) -> Optional[Path]:
        """Find an existing Windows-equivalent directory name, if any."""

        desired = name.casefold()
        try:
            for child in root.iterdir():
                if child.name.casefold() == desired:
                    return child
        except OSError:
            # mkdir still provides a safe, exclusive final check.  Returning
            # no pre-flight collision here avoids converting a transient
            # directory listing issue into a destructive operation.
            return None
        return None

    @staticmethod
    def _setup_template(recipe_name: str, *, actor: Optional[str]) -> dict[str, Any]:
        """Build a transparent placeholder that cannot act as a golden recipe."""

        actor_name = str(actor or os.environ.get("USERNAME") or os.environ.get("USER") or "unknown").strip() or "unknown"
        return {
            "schema_version": 1,
            "recipe_name": recipe_name,
            "setup_required": True,
            "setup_state": _SETUP_REQUIRED_STATE,
            "production_ready": False,
            "golden_image_path": None,
            "tolerance_mm": {"x": None, "y": None, "angle": None},
            "tolerance_px": {"x": None, "y": None, "angle": None},
            "setup_notes": [
                "This recipe was created empty by VG VISTA.",
                "Capture and review a golden reference before enabling Auto Mode.",
                "Set the calibrated physical tolerances after golden capture.",
            ],
            "creation": {
                "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                "created_by": actor_name,
            },
        }

    @staticmethod
    def _write_new_config(path: Path, payload: dict[str, Any]) -> None:
        """Create JSON exactly once; exclusive mode prevents any overwrite."""

        content = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        completed = False
        try:
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            completed = True
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            if not completed:
                # ``O_EXCL`` proves this call owns the new file.  Do not leave
                # a truncated setup JSON that could be mistaken for a recipe.
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def _failure(
        recipe: str,
        message: str,
        errors: tuple[str, ...],
        *,
        recipe_directory: Optional[str] = None,
    ) -> RecipeCreationResult:
        return RecipeCreationResult(
            created=False,
            recipe=recipe,
            message=message,
            recipe_directory=recipe_directory,
            setup_required=True,
            errors=errors,
        )
