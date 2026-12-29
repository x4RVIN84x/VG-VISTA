"""Recover a dotted ceramic-frit envelope independently of scene brightness.

This extracts a reproducible image boundary, not a physical glass calibration.
The caller still has to verify that both sides and the lower datum are visible.
"""
from __future__ import annotations

import cv2
import numpy as np


def segment_frit_envelope(
    image: np.ndarray, *, feature_ksize: int = 21, threshold_bias: float = 0.0, close_ksize: int = 0,
):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    kernel_size = max(9, int(feature_ksize) | 1)
    # Local dark detail survives changing background brightness/reflections;
    # a global dark/light threshold instead tends to select the room reflection.
    blackhat = cv2.morphologyEx(
        gray, cv2.MORPH_BLACKHAT,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size)),
    )
    # Clear gaps between black frit dots can appear bright against a dark
    # background, so texture must survive either local contrast polarity.
    whitehat = cv2.morphologyEx(
        gray, cv2.MORPH_TOPHAT,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size)),
    )
    detail = cv2.max(blackhat, whitehat)
    dots = np.zeros_like(gray)
    dot_centers = []
    thresholds = []
    # Filter polarities separately: their union before component filtering can
    # connect alternating dots/gaps into one large lattice and erase all dots.
    for response in (blackhat, whitehat):
        otsu, _ = cv2.threshold(response, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        threshold = float(np.clip(max(10.0, float(otsu) * 0.65) + threshold_bias, 1., 255.))
        thresholds.append(threshold)
        dots_raw = (response > threshold).astype(np.uint8) * 255
        count, labels, stats, centers = cv2.connectedComponentsWithStats(dots_raw, 8)
        keep = np.zeros(count, np.uint8)
        for label in range(1, count):
            _x, _y, width, height, area = map(int, stats[label])
            if not (3 <= area <= kernel_size * kernel_size * 1.2):
                continue
            if max(width, height) > 1.6 * kernel_size:
                continue
            if max(width, height) / max(1, min(width, height)) > 2.8:
                continue
            if area / max(1, width * height) < 0.28:
                continue
            keep[label] = 255
            dot_centers.append(centers[label])
        dots = cv2.bitwise_or(dots, keep[labels])
    debug = {
        "dot_count": len(dot_centers), "threshold": thresholds[0],
        "blackhat": detail, "dots": dots,
    }
    if len(dot_centers) < 40:
        debug["reason"] = "not_enough_frit_dots"
        return None, debug

    coordinates = np.asarray(dot_centers, np.float32)
    # Estimate spacing from a bounded sample; dot diameter changes across a
    # printed gradient, whereas spacing is usually considerably more stable.
    sample = coordinates[np.linspace(0, len(coordinates) - 1, min(160, len(coordinates)), dtype=int)]
    distances = np.sum((sample[:, None, :] - coordinates[None, :, :]) ** 2, axis=2)
    distances[distances < 1.] = np.inf
    pitch = float(np.median(np.sqrt(np.min(distances, axis=1))))
    pitch = float(np.clip(pitch, 3., kernel_size * 2.))
    density = cv2.GaussianBlur(dots.astype(np.float32) / 255., (0, 0), sigmaX=pitch)
    positive = density[density > 0.01]
    if not positive.size:
        debug["reason"] = "empty_frit_density"
        return None, debug
    # A relative density level preserves the envelope under moderate exposure
    # changes. The level is a segmentation convention and must be validated
    # against this product's approved reference, not called a physical edge.
    level = max(0.025, float(np.percentile(positive, 90)) * 0.20)
    mask = (density >= level).astype(np.uint8) * 255
    bridge = (int(close_ksize) | 1) if close_ksize > 0 else max(3, int(round(pitch * 1.5)) | 1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((bridge, bridge), np.uint8))
    # Plate/glare can leave holes in the print field; fill only enclosed holes.
    padded = cv2.copyMakeBorder(mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    flooded = padded.copy()
    cv2.floodFill(flooded, None, (0, 0), 255)
    mask = cv2.bitwise_or(padded, cv2.bitwise_not(flooded))[1:-1, 1:-1]
    debug.update(reason="ok", pitch_px=pitch, density_level=level, density=density, mask=mask)
    return mask, debug


def validate_frit_geometry(boundary, model, frame_debug, width: int, height: int):
    """Require interior evidence for the three measured boundary sections.

    Top clipping is allowed: it is not part of the bottom coordinate frame.
    The lower corners cannot be inferred beyond the acquired camera image.
    """
    points = np.asarray(boundary, np.float32).reshape(-1, 2)
    bottom_clipped = points[:, 1] >= height - 3
    if np.count_nonzero(bottom_clipped) >= max(8, int(.02 * width)):
        return {"ok": False, "reason": "notch_bottom_clipped"}
    anchors = model["anchors"]
    for name in ("bottom_left", "bottom_right"):
        x, y = anchors[name]
        if not (3 < x < width - 4 and 3 < y < height - 4):
            return {"ok": False, "reason": "notch_corner_outside_view"}
    # Two tangents to a clipped, shallow arc can intersect its putative floor
    # almost at the same point. Interior intersections alone do not make those
    # tangents visible sidewalls. Reject this degenerate three-line model.
    visible_span = float(np.ptp(points[:, 0]))
    corner_span = float(np.linalg.norm(
        np.asarray(anchors["bottom_right"]) - anchors["bottom_left"]
    ))
    if corner_span < .15 * visible_span:
        return {"ok": False, "reason": "collapsed_notch_reference"}
    groups = frame_debug["points_local"]
    for name in ("left_wall", "right_wall"):
        side = np.asarray(groups[name], np.float32)
        if np.ptp(side[:, 1]) < max(10., .035 * height):
            return {"ok": False, "reason": "insufficient_visible_side_support"}
        if np.mean((side[:, 0] <= 3) | (side[:, 0] >= width - 4)) > .10:
            return {"ok": False, "reason": "notch_side_clipped"}
    bottom = np.asarray(groups["bottom"], np.float32)
    if np.ptp(bottom[:, 0]) < max(24., .08 * width):
        return {"ok": False, "reason": "insufficient_bottom_support"}
    frame = model["frame"]
    left = np.asarray(frame["left_line"][:2], np.float64)
    right = np.asarray(frame["right_line"][:2], np.float64)
    separation = abs(float(left[0] * right[1] - left[1] * right[0]))
    if separation < .15:
        return {"ok": False, "reason": "parallel_notch_sides"}
    return {"ok": True, "reason": "ok"}
