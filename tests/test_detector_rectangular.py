from __future__ import annotations

import unittest

import cv2
import numpy as np

import detector
from tests.test_baseplate_candidates import add_plate, dotted_scene


class RectangularDetectorIntegrationTests(unittest.TestCase):
    def setUp(self):
        detector.reset_baseplate_detection_hysteresis()

    def tearDown(self):
        detector.reset_baseplate_detection_hysteresis()

    def detect(self, image, **kwargs):
        return detector.detect_baseplate(
            image,
            candidate_mode="rectangular",
            expected_size_px=(58, 88),
            return_debug=True,
            **kwargs,
        )

    def test_dense_frit_does_not_become_a_baseplate(self):
        center, angle, contour, debug = self.detect(dotted_scene())
        self.assertIsNone(center)
        self.assertIsNone(angle)
        self.assertIsNone(contour)
        self.assertFalse(debug["fresh_candidate"])
        self.assertFalse(debug["held"])

    def test_bright_glare_and_large_distractor_do_not_hide_the_real_plate(self):
        image = dotted_scene()
        # A large irregular connected region and a narrow bright reflection
        # reproduce competitors that area-first external-contour ranking favors.
        polygon = np.array([[28, 38], [168, 36], [198, 104], [160, 240], [22, 256]], np.int32)
        cv2.fillPoly(image, [polygon], (235, 235, 235))
        cv2.rectangle(image, (215, 30), (440, 44), (255, 255, 255), -1)
        # Even a saturated reflection of the expected projected dimensions must
        # lose to the plate with real, unsaturated boundary evidence.
        cv2.rectangle(image, (211, 159), (269, 247), (255, 255, 255), -1)
        add_plate(image, center=(360, 170), angle=18.)
        center, angle, contour, debug = self.detect(image)
        self.assertIsNotNone(contour)
        np.testing.assert_allclose(center, (360, 170), atol=3.)
        self.assertLess(abs(angle - 18.), 3.)
        self.assertTrue(debug["fresh_candidate"])
        self.assertFalse(debug["held"])
        self.assertGreater(debug["rejection_counts"].get("saturated_glare", 0), 0)
        self.assertGreater(debug["rejection_counts"].get("expected_size", 0), 0)

    def test_good_frame_then_missing_part_never_holds_the_plate(self):
        present = dotted_scene()
        add_plate(present)
        center, _, _, debug = self.detect(present)
        self.assertIsNotNone(center)
        self.assertTrue(debug["fresh_candidate"])
        for _ in range(3):
            center, angle, contour, debug = self.detect(dotted_scene())
            self.assertIsNone(center)
            self.assertIsNone(angle)
            self.assertIsNone(contour)
            self.assertFalse(debug["fresh_candidate"])
            self.assertFalse(debug["held"])

    def test_padding_cannot_select_an_object_outside_the_supplied_roi(self):
        frame = dotted_scene()
        add_plate(frame, center=(350, 155))
        center, _, _, _ = self.detect(frame)
        self.assertIsNotNone(center)
        roi = (0, 0, 200, 300)
        center, angle, contour, debug = self.detect(
            frame[:, :200],
            full_image_bgr=frame,
            roi_xywh_abs=roi,
            padding=1000,
        )
        self.assertIsNone(center)
        self.assertIsNone(angle)
        self.assertIsNone(contour)
        self.assertEqual(debug["stage"], "rectangular_candidate")
        self.assertFalse(debug["held"])

    def test_relative_coordinates_and_three_value_public_return_are_preserved(self):
        full = dotted_scene()
        add_plate(full, center=(280, 160), angle=-20.)
        crop = full[70:260, 200:390]
        center, angle, contour = detector.detect_baseplate(
            crop,
            full_image_bgr=full,
            roi_xywh_abs=(200, 70, 190, 190),
            candidate_mode="rectangular",
            expected_size_px=(58, 88),
        )
        np.testing.assert_allclose(center, (80, 90), atol=3.)
        self.assertLess(abs(angle + 20.), 3.)
        self.assertTrue(np.all(contour[:, :, 0] < crop.shape[1]))
        self.assertTrue(np.all(contour[:, :, 1] < crop.shape[0]))

    def test_two_similarly_plausible_separate_plates_fail_as_ambiguous(self):
        image = dotted_scene()
        add_plate(image, center=(140, 160))
        add_plate(image, center=(340, 160))
        center, angle, contour, debug = self.detect(image)
        self.assertIsNone(center)
        self.assertIsNone(angle)
        self.assertIsNone(contour)
        self.assertEqual(debug["reason"], "ambiguous_baseplates")
        self.assertFalse(debug["fresh_candidate"])

    def test_unknown_profile_is_not_silently_treated_as_legacy(self):
        with self.assertRaisesRegex(ValueError, "Unknown baseplate candidate mode"):
            detector.detect_baseplate(dotted_scene(), candidate_mode="rectangluar")


if __name__ == "__main__":
    unittest.main()
