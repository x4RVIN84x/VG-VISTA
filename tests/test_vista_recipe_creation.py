from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from hmi_app.core.recipe_manager import RecipeManager
from hmi_app.vista_recipe_creation import RecipeCreationService


class RecipeCreationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.recipes_root = self.root / "recipes"
        self.manager = RecipeManager(str(self.recipes_root))
        self.service = RecipeCreationService(self.manager)

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def test_create_makes_setup_required_template_without_a_golden_image(self) -> None:
        result = self.service.create("C920-NEW", actor="operator-a")

        self.assertTrue(result.created)
        self.assertTrue(result.setup_required)
        self.assertEqual("C920-NEW", result.recipe)
        recipe_dir = self.recipes_root / "C920-NEW"
        config_path = recipe_dir / "golden_config.json"
        self.assertTrue(config_path.is_file())
        self.assertFalse((recipe_dir / "golden.png").exists())
        self.assertFalse((recipe_dir / "golden.jpg").exists())

        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertTrue(config["setup_required"])
        self.assertEqual("AWAITING_GOLDEN_CAPTURE", config["setup_state"])
        self.assertFalse(config["production_ready"])
        self.assertIsNone(config["golden_image_path"])
        self.assertEqual("operator-a", config["creation"]["created_by"])
        self.assertEqual(["C920-NEW"], self.manager.list_recipes())
        status = self.service.setup_status("C920-NEW")
        self.assertTrue(status.exists)
        self.assertTrue(status.setup_required)
        self.assertFalse(status.production_ready)
        with self.assertRaises(ValueError):
            self.manager.load("C920-NEW")

    def test_existing_directory_is_never_adopted_or_overwritten(self) -> None:
        recipe_dir = self.recipes_root / "Existing"
        recipe_dir.mkdir(parents=True)
        sentinel = recipe_dir / "operator-note.txt"
        golden = recipe_dir / "golden.png"
        config = recipe_dir / "golden_config.json"
        sentinel.write_text("do not touch", encoding="utf-8")
        golden.write_bytes(b"existing golden bytes")
        config.write_text('{"keep": "existing config"}\n', encoding="utf-8")
        golden_before = golden.read_bytes()
        config_before = config.read_bytes()

        result = self.service.create("Existing")

        self.assertFalse(result.created)
        self.assertIn("already in use", result.message)
        self.assertEqual("do not touch", sentinel.read_text(encoding="utf-8"))
        self.assertEqual(golden_before, golden.read_bytes())
        self.assertEqual(config_before, config.read_bytes())

    def test_casefold_collision_is_rejected_for_windows_deployment(self) -> None:
        first = self.service.create("C920_NEW")
        config_path = self.recipes_root / "C920_NEW" / "golden_config.json"
        before = config_path.read_bytes()

        second = self.service.create("c920_new")

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(before, config_path.read_bytes())
        self.assertEqual(["C920_NEW"], sorted(path.name for path in self.recipes_root.iterdir()))

    def test_invalid_names_do_not_create_directories_or_escape_the_root(self) -> None:
        for name in ("", "../outside", r"C:\\outside", "A/B", ".", "NUL", "trailing."):
            with self.subTest(name=name):
                result = self.service.create(name)
                self.assertFalse(result.created)
                self.assertTrue(result.errors)

        self.assertFalse(self.recipes_root.exists())


if __name__ == "__main__":
    unittest.main()
