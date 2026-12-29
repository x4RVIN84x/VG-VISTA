"""Dotted-frit segmentation and missing-datum regression cases."""
import unittest

import cv2
import numpy as np

from detector import detect_notch_dark_region_frame_local
from notch_frit import segment_frit_envelope, validate_frit_geometry


def dotted_notch(*, clip_bottom=False, reflection=True):
    height, width = 480, 800
    x, y = np.meshgrid(np.arange(width), np.arange(height))
    brightness = 115 + .08 * x + .08 * y + 28 * np.sin(x / 130)
    gray = np.clip(brightness, 0, 255).astype(np.uint8)
    region = np.zeros_like(gray)
    polygon = np.array([[60, 0], [740, 0], [740, 100], [560, 355], [500, 395], [300, 395], [240, 355], [60, 100]])
    if clip_bottom:
        polygon[:, 1] = np.rint(polygon[:, 1] * 1.65).astype(int)
    cv2.fillPoly(region, [polygon], 255)
    for cy in range(3, height, 10):
        for cx in range(3 + (cy // 10 % 2) * 5, width, 10):
            if region[cy, cx]:
                cv2.circle(gray, (cx, cy), 3, 18, -1)
    if reflection:
        cv2.ellipse(gray, (420, 290), (105, 28), 5, 0, 360, 250, -1)
        cv2.rectangle(gray, (50, 430), (170, 440), 255, -1)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


class FritNotchTests(unittest.TestCase):
    def test_interior_tangent_intersections_are_not_enough_for_a_datum(self):
        # Reproduces the collapsed frame observed on the first real Samand
        # capture: a broad visible print arc but only 66 pixels between the
        # supposed lower sidewall intersections. Both corners are in view.
        xs = np.linspace(20, 1243, 300)
        boundary = np.column_stack((xs, 550 - .0003 * (xs - 500) ** 2))
        model = {"anchors": {"bottom_left": (456.6, 524.5), "bottom_right": (520.5, 509.8)}}
        result = validate_frit_geometry(boundary, model, {}, 1280, 720)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "collapsed_notch_reference")

    def test_dot_envelope_survives_brightness_gradient_and_glare(self):
        image = dotted_notch()
        result = detect_notch_dark_region_frame_local(image, (0, 0, 800, 480), segmentation_mode="frit_envelope")
        self.assertTrue(result["ok"], result.get("reason"))
        self.assertEqual(result["notch_frame"]["segmentation_mode"], "frit_envelope")
        x, y = result["origin"]
        self.assertAlmostEqual(x, 400, delta=16)
        self.assertAlmostEqual(y, 395, delta=20)
        self.assertLess(abs(result["angle_deg"]), 3.)

    def test_cropped_bottom_is_not_a_reference_line(self):
        image = dotted_notch(clip_bottom=True)
        result = detect_notch_dark_region_frame_local(image, (0, 0, 800, 480), segmentation_mode="frit_envelope")
        self.assertFalse(result["ok"])
        self.assertIn(result["reason"], {"notch_bottom_clipped", "notch_corner_outside_view", "not_enough_side_wall_points"})

    def test_reverse_contrast_still_uses_print_envelope(self):
        image = 255 - dotted_notch(reflection=False)
        result = detect_notch_dark_region_frame_local(image, (0, 0, 800, 480), segmentation_mode="frit_envelope")
        self.assertTrue(result["ok"], result.get("reason"))
        self.assertAlmostEqual(result["origin"][0], 400, delta=16)
        self.assertAlmostEqual(result["origin"][1], 395, delta=20)

    def test_plate_inside_print_does_not_define_notch_origin(self):
        image = dotted_notch(reflection=False)
        cv2.rectangle(image, (355, 210), (445, 330), (210, 210, 210), -1)
        result = detect_notch_dark_region_frame_local(image, (0, 0, 800, 480), segmentation_mode="frit_envelope")
        self.assertTrue(result["ok"], result.get("reason"))
        self.assertAlmostEqual(result["origin"][0], 400, delta=16)
        self.assertAlmostEqual(result["origin"][1], 395, delta=20)

    def test_bright_room_without_print_does_not_create_datum(self):
        image = np.full((480, 800, 3), 140, np.uint8)
        cv2.circle(image, (440, 110), 45, (255, 255, 255), -1)
        cv2.rectangle(image, (40, 390), (360, 410), (255, 255, 255), -1)
        mask, debug = segment_frit_envelope(image)
        self.assertIsNone(mask)
        self.assertEqual(debug["reason"], "not_enough_frit_dots")

    def test_full_frame_dot_texture_is_rejected_as_clipped(self):
        image = np.full((480, 800, 3), 180, np.uint8)
        for y in range(4, 480, 10):
            for x in range(4, 800, 10):
                cv2.circle(image, (x, y), 3, (20, 20, 20), -1)
        result = detect_notch_dark_region_frame_local(image, (0, 0, 800, 480), segmentation_mode="frit_envelope")
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
