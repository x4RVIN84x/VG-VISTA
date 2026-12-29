"""Read-only vision bootstrap for a selected recipe awaiting its first golden."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np

from hmi_app.core.models import Recipe
from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_recipe_creation import RecipeCreationService


_GENERIC_DETECTOR_DEFAULTS = {
    "notch_segmentation_mode": "dark_region",
    "baseplate_candidate_mode": "rectangular",
    "notch_blur_ksize": 21,
    "notch_close_ksize": 19,
    "notch_open_ksize": 7,
}


def load_staged_vision_recipe(manager: RecipeManager, recipe_name: str) -> Optional[Recipe]:
    """Return independent setup geometry, or None for a normal golden recipe.

    Only an explicitly staged flat configuration without a golden path may
    use the placeholder image. A missing/broken configured golden is an error
    for the normal loader; it must never be replaced by another product.
    """

    name, errors = RecipeCreationService.validate_name(recipe_name)
    if errors:
        raise ValueError("; ".join(errors))
    root = Path(manager.recipes_root).expanduser().resolve()
    recipe_directory = (root / name).resolve()
    if recipe_directory.parent != root:
        raise ValueError("Recipe configuration must remain inside its selected recipe directory")
    configuration_path = recipe_directory / "golden_config.json"
    if not configuration_path.is_file():
        return None  # The normal loader also supports legacy nested configs.
    if configuration_path.resolve().parent != recipe_directory:
        raise ValueError("Recipe configuration points outside its selected recipe directory")

    selected = json.loads(configuration_path.read_text(encoding="utf-8"))
    if not isinstance(selected, dict):
        raise ValueError("Recipe configuration must be a JSON object")
    if selected.get("setup_required") is not True or selected.get("golden_image_path") not in (None, ""):
        return None

    configuration = {**_GENERIC_DETECTOR_DEFAULTS, **selected}
    configuration["recipe_name"] = name
    configuration["setup_required"] = True
    configuration["production_ready"] = False
    # This array only satisfies Recipe's legacy container contract. The
    # staged engine uses the actual live frame and invents no reference ROI,
    # expected position, physical dimensions, scale or tolerance.
    placeholder = np.zeros((720, 1280, 3), dtype=np.uint8)
    return Recipe(
        name=name,
        recipe_dir=str(recipe_directory),
        config_name=name,
        config_dir=str(recipe_directory),
        config_path=str(configuration_path),
        golden_image_path="",
        cfg=configuration,
        golden_bgr=placeholder,
        is_legacy=False,
    )
