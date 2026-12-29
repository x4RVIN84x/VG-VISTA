from __future__ import annotations

import unittest
import json
from pathlib import Path

import cv2
import numpy as np

from baseplate_candidates import find_baseplate_candidates


def dotted_scene() -> np.ndarray:
    image = np.full((300, 480, 3), 145, dtype=np.uint8)
    for y in range(12, 265, 10):
        for x in range(10, 475, 10):
            cv2.circle(image, (x + (y // 10 % 2) * 3, y), 3, (20, 20, 20), -1)
    return image


def add_plate(image: np.ndarray, center=(260, 165), angle=0.) -> np.ndarray:
    rect = (tuple(map(float, center)), (58., 88.), float(angle))
    box = np.rint(cv2.boxPoints(rect)).astype(np.int32)
    cv2.fillConvexPoly(image, box, (25, 25, 25))
    inner = np.rint(cv2.boxPoints((rect[0], (50., 80.), rect[2]))).astype(np.int32)
    cv2.fillConvexPoly(image, inner, (205, 205, 205))
    return box.reshape(-1, 1, 2)


class BaseplateCandidateTests(unittest.TestCase):
    def test_dense_frit_without_plate_has_no_candidate(self):
        candidates, debug = find_baseplate_candidates(dotted_scene(), expected_size_px=(58, 88))
        self.assertEqual(candidates, [])
        self.assertFalse(debug["ok"])

    def test_narrow_and_saturated_glare_is_not_a_plate(self):
        image = dotted_scene()
        cv2.rectangle(image, (55, 80), (255, 91), (255, 255, 255), -1)
        cv2.rectangle(image, (320, 130), (378, 218), (255, 255, 255), -1)
        candidates, debug = find_baseplate_candidates(image, expected_size_px=(58, 88))
        self.assertEqual(candidates, [])
        self.assertGreater(debug["rejection_counts"].get("saturated_glare", 0), 0)

    def test_plate_is_recovered_inside_dotted_frit(self):
        image = dotted_scene()
        add_plate(image)
        candidates, _debug = find_baseplate_candidates(image, expected_size_px=(58, 88))
        self.assertTrue(candidates)
        np.testing.assert_allclose(candidates[0]["center"], (260, 165), atol=3)

    def test_displaced_rotated_plate_is_not_rejected_as_alignment_error(self):
        for angle in (-39., 27., 66.):
            with self.subTest(angle=angle):
                image = dotted_scene()
                add_plate(image, center=(145, 145), angle=angle)
                candidates, _debug = find_baseplate_candidates(image, expected_size_px=(58, 88))
                self.assertTrue(candidates)
                np.testing.assert_allclose(candidates[0]["center"], (145, 145), atol=3)
                angle_error = (candidates[0]["angle"] - angle + 90.) % 180. - 90.
                self.assertLess(abs(angle_error), 3.)

    def test_plain_baseline_and_seed_contours_use_same_gates(self):
        image = np.full((300, 480, 3), 70, dtype=np.uint8)
        contour = add_plate(image)
        candidates, debug = find_baseplate_candidates(image, contours=[contour], expected_size_px=(58, 88))
        self.assertEqual(len(candidates), 1)
        self.assertFalse(debug["used_search"])

    def test_frit_boundary_seed_cannot_bypass_plausibility(self):
        image = dotted_scene()
        giant = np.array([[[4, 10]], [[470, 10]], [[470, 260]], [[4, 260]]], np.int32)
        candidates, debug = find_baseplate_candidates(image, contours=[giant], expected_size_px=(58, 88), search=False)
        self.assertEqual(candidates, [])
        self.assertIn("expected_size", debug["rejection_counts"])

    def test_no_current_edge_evidence_rejects_rectangular_hypothesis(self):
        image = np.full((300, 480, 3), 100, dtype=np.uint8)
        contour = np.rint(cv2.boxPoints(((250., 150.), (58., 88.), 0.))).astype(np.int32).reshape(-1, 1, 2)
        candidates, debug = find_baseplate_candidates(image, contours=[contour], expected_size_px=(58, 88), search=False)
        self.assertEqual(candidates, [])
        self.assertIn("incomplete_rectangle_edges", debug["rejection_counts"])

    def test_square_recipe_aspect_overrides_generic_aspect_bounds(self):
        image = np.full((200, 200, 3), 60, dtype=np.uint8)
        cv2.rectangle(image, (65, 65), (130, 130), (190, 190, 190), -1)
        candidates, _ = find_baseplate_candidates(image, expected_aspect=1., aspect_min=1.2, aspect_max=1.5)
        self.assertTrue(candidates)

    def test_clipped_plate_is_rejected(self):
        image = dotted_scene()
        add_plate(image, center=(2, 120))
        candidates, debug = find_baseplate_candidates(image, expected_size_px=(58, 88))
        self.assertEqual(candidates, [])
        self.assertGreater(debug["rejection_counts"].get("clipped_or_border", 0), 0)

    def test_invalid_images_and_invalid_calibration_fail_explicitly(self):
        candidates, debug = find_baseplate_candidates(None)
        self.assertEqual(candidates, [])
        self.assertEqual(debug["reason"], "empty_window")
        with self.assertRaises(ValueError):
            find_baseplate_candidates(dotted_scene(), expected_size_px=(0, 88))

    def test_missing_part_after_good_frame_cannot_reuse_previous_candidate(self):
        present = dotted_scene()
        add_plate(present)
        candidates, _ = find_baseplate_candidates(present, expected_size_px=(58, 88))
        self.assertTrue(candidates)
        candidates, debug = find_baseplate_candidates(dotted_scene(), expected_size_px=(58, 88))
        self.assertEqual(candidates, [])
        self.assertFalse(debug["ok"])

    def test_shipped_golden_plates_remain_detectable(self):
        root = Path(__file__).resolve().parents[1]
        for recipe in ("C920PRO_J4_TEST", "C920PRO_207_BSTEST"):
            with self.subTest(recipe=recipe):
                path = root / "recipes" / recipe
                config = json.loads((path / "golden_config.json").read_text(encoding="utf-8"))
                frame = cv2.imread(str(path / "golden.png"))
                self.assertIsNotNone(frame)
                x, y, width, height = config["baseplate_roi"]
                expected_size = (config["baseplate_width_mm"] * config["px_per_mm"], config["baseplate_height_mm"] * config["px_per_mm"])
                candidates, _ = find_baseplate_candidates(frame[y:y + height, x:x + width], expected_size_px=expected_size)
                self.assertEqual(len(candidates), 1)
                np.testing.assert_allclose(candidates[0]["center"], config["expected_center"], atol=3.)


if __name__ == "__main__":
    unittest.main()
