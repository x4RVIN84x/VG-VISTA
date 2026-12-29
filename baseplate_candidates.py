"""Stateless, conservative rectangle candidates for an opt-in baseplate search.

All coordinates are relative to the supplied image. Nothing here changes a recipe,
tracks an old detection, or treats a score as calibrated confidence. Callers must
still establish the notch datum before reporting notch-relative measurements.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

import cv2
import numpy as np


def _angle(rect: Any) -> float:
    (_cx, _cy), (width, height), angle = rect
    if width < height:
        angle += 90.0
    return float((angle - 90.0 + 90.0) % 180.0 - 90.0)


def _side_evidence(gray: np.ndarray, box: np.ndarray, threshold: float) -> tuple[list[float], list[float]]:
    """Measure continuous, consistently signed edges on each rectangle side.

    A frit dot may create a strong gradient, but the alternating signs and gaps
    along a side should not count as one continuous metal boundary. Small normal
    offsets accommodate a dark rim and the pixel rounding of minAreaRect.
    """
    supports, contrasts = [], []
    for index in range(4):
        start, end = box[index], box[(index + 1) % 4]
        direction = end - start
        length = float(np.linalg.norm(direction))
        normal = np.array([-direction[1], direction[0]], np.float32) / max(length, 1.0)
        count = max(12, min(160, int(length)))
        points = start[None, :] + np.linspace(.12, .88, count, dtype=np.float32)[:, None] * direction
        best_support, best_contrast = 0.0, 0.0
        for offset in (-4., -2., 0., 2., 4.):
            a = points + normal * (offset - 2.)
            b = points + normal * (offset + 2.)
            values_a = cv2.remap(gray, a[:, 0].reshape(1, -1), a[:, 1].reshape(1, -1), cv2.INTER_LINEAR)
            values_b = cv2.remap(gray, b[:, 0].reshape(1, -1), b[:, 1].reshape(1, -1), cv2.INTER_LINEAR)
            differences = values_b.astype(np.float32).ravel() - values_a.astype(np.float32).ravel()
            positive = float(np.mean(differences >= threshold))
            negative = float(np.mean(differences <= -threshold))
            support = max(positive, negative)
            if support > best_support:
                best_support = support
                best_contrast = float(abs(np.median(differences)))
        supports.append(best_support)
        contrasts.append(best_contrast)
    return supports, contrasts


def find_baseplate_candidates(
    image: np.ndarray,
    *,
    contours: Iterable[np.ndarray] = (),
    expected_size_px: tuple[float, float] | None = None,
    expected_aspect: float | None = None,
    area_min_frac: float = .003,
    area_max_frac: float = .35,
    aspect_min: float = 1.0,
    aspect_max: float = 3.0,
    min_side_px: float = 12.0,
    border_margin: int = 2,
    size_tolerance: float = .40,
    aspect_tolerance: float = .30,
    rectangularity_min: float = .72,
    solidity_min: float = .85,
    edge_support_min: float = .55,
    side_contrast_min: float = 8.0,
    saturation_max: float = .65,
    blur_ksize: int = 3,
    canny_low: int = 35,
    canny_high: int = 100,
    close_iter: int = 1,
    search: bool = True,
    max_diagnostics: int = 24,
    keep_images: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return plausible plates, strongest first, plus rejection diagnostics.

    ``expected_size_px`` is a pair of projected image dimensions, in either
    order; pass dimensions derived from a validated scale for the current camera
    position. It constrains size without constraining center or rotation.
    ``expected_aspect`` takes precedence over generic aspect bounds. If omitted,
    it is derived from expected size when provided. Size limits are deliberately
    wider than measurement tolerances: they discriminate objects, not QC results.

    Existing contours are evaluated first. When any pass, no additional image
    search is necessary. Otherwise ``search=True`` retrieves nested contours
    from a texture-smoothed image and threshold masks, rather than considering
    only the external connected frit field. Set ``search=False`` to validate
    existing contours only. Every pathway uses the same hard gates.
    """
    debug: dict[str, Any] = {"ok": False, "reason": "no_plausible_baseplate", "rejected": [], "rejection_counts": {}, "examined": 0}
    if image is None or not isinstance(image, np.ndarray) or image.size == 0:
        debug["reason"] = "empty_window"
        return [], debug
    if image.dtype != np.uint8 or image.ndim not in (2, 3) or (image.ndim == 3 and image.shape[2] not in (3, 4)):
        debug["reason"] = "unsupported_image"
        return [], debug
    if not (0 <= area_min_frac < area_max_frac <= 1 and 0 <= size_tolerance < 1 and 0 <= aspect_tolerance < 1):
        raise ValueError("Invalid candidate area or size/aspect tolerance")
    if expected_size_px is not None:
        expected = np.sort(np.asarray(expected_size_px, dtype=float))
        if expected.shape != (2,) or not np.isfinite(expected).all() or np.any(expected <= 0):
            raise ValueError("expected_size_px must contain two positive finite dimensions")
        if expected_aspect is None:
            expected_aspect = float(expected[1] / expected[0])
    else:
        expected = None
    if expected_aspect is not None:
        if not np.isfinite(expected_aspect) or expected_aspect <= 0:
            raise ValueError("expected_aspect must be positive and finite")
        expected_aspect = max(float(expected_aspect), 1. / float(expected_aspect))

    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY if image.shape[2] == 4 else cv2.COLOR_BGR2GRAY)
    # Median filtering suppresses the small ceramic dots while retaining the
    # plate rim; mild Gaussian smoothing reduces one-pixel gradient noise.
    kernel = max(3, int(blur_ksize) | 1)
    smooth = cv2.GaussianBlur(cv2.medianBlur(gray, 5), (kernel, kernel), 0)
    if keep_images:
        debug["dbg"] = {"gray0": gray, "gray3_blur": smooth}
    height, width = gray.shape
    window_area = float(width * height)
    rejected: Counter[str] = Counter()
    accepted: list[dict[str, Any]] = []
    seen: set[tuple[int, ...]] = set()

    def examine(contour: np.ndarray, source: str) -> None:
        c = np.asarray(contour)
        if c.size < 6 or not np.isfinite(c).all():
            rejected["invalid_contour"] += 1
            return
        c = c.astype(np.float32).reshape(-1, 1, 2)
        rect = cv2.minAreaRect(c)
        (cx, cy), dimensions, _orientation = rect
        short, long = sorted(map(float, dimensions))
        if short < min_side_px:
            rejected["too_small"] += 1
            return
        box = cv2.boxPoints(rect)
        # Collapse duplicated edge/threshold contours; retain distinct physical
        # objects so callers can inspect ambiguity rather than invent a match.
        key = tuple(int(round(value / 2.)) for value in (cx, cy, short, long))
        if key in seen:
            return
        seen.add(key)
        debug["examined"] += 1
        area = abs(float(cv2.contourArea(c)))
        rect_area = short * long
        aspect = long / short
        hull_area = float(cv2.contourArea(cv2.convexHull(c)))
        metrics: dict[str, Any] = {
            "area_frac": area / window_area,
            "aspect": aspect,
            "short_side_px": short,
            "long_side_px": long,
            "rectangularity": area / rect_area,
            "solidity": area / max(hull_area, 1.),
        }
        reasons = []
        if np.any(box[:, 0] <= border_margin) or np.any(box[:, 0] >= width - 1 - border_margin) or np.any(box[:, 1] <= border_margin) or np.any(box[:, 1] >= height - 1 - border_margin):
            reasons.append("clipped_or_border")
        if not area_min_frac <= metrics["area_frac"] <= area_max_frac:
            reasons.append("area")
        if expected_aspect is not None:
            if abs(aspect / expected_aspect - 1.) > aspect_tolerance:
                reasons.append("expected_aspect")
        elif not aspect_min <= aspect <= aspect_max:
            reasons.append("aspect")
        if expected is not None:
            errors = np.abs(np.asarray([short, long]) / expected - 1.)
            metrics["size_error"] = float(np.max(errors))
            if np.any(errors > size_tolerance):
                reasons.append("expected_size")
        if metrics["rectangularity"] < rectangularity_min:
            reasons.append("nonrectangular")
        if metrics["solidity"] < solidity_min:
            reasons.append("nonsolid")
        if not reasons:
            supports, contrasts = _side_evidence(smooth, box, side_contrast_min)
            metrics["side_support"] = supports
            metrics["side_contrast"] = contrasts
            # All four sides need current-frame evidence. A bounding rectangle
            # around an irregular frit/reflection blob is insufficient.
            if min(supports) < edge_support_min:
                reasons.append("incomplete_rectangle_edges")
            mask = np.zeros_like(gray)
            cv2.fillConvexPoly(mask, np.rint(box).astype(np.int32), 255)
            mask = cv2.erode(mask, np.ones((5, 5), np.uint8))
            values = gray[mask > 0]
            metrics["saturation_frac"] = float(np.mean(values >= 250)) if values.size else 1.
            if metrics["saturation_frac"] > saturation_max:
                reasons.append("saturated_glare")
        if reasons:
            rejected.update(reasons)
            if len(debug["rejected"]) < max_diagnostics:
                debug["rejected"].append({"center": (float(cx), float(cy)), "source": source, "reasons": reasons, "metrics": metrics})
            return
        score = (2. * min(metrics["side_support"]) + metrics["rectangularity"] + metrics["solidity"] - metrics.get("size_error", 0.) - .5 * metrics["saturation_frac"])
        candidate = {"contour": np.rint(c).astype(np.int32), "center": (float(cx), float(cy)), "angle": _angle(rect), "rect": rect, "score": float(score), "metrics": metrics, "source": source}
        # The same plate creates an inner and outer rim candidate. Keep one
        # representative; don't let duplicate hypotheses masquerade as objects.
        for index, previous in enumerate(accepted):
            distance = np.linalg.norm(np.asarray(previous["center"]) - (cx, cy))
            previous_size = sorted(previous["rect"][1])
            if distance < .12 * short and np.max(np.abs(np.asarray(previous_size) / (short, long) - 1.)) < .20:
                if score > previous["score"]:
                    accepted[index] = candidate
                return
        accepted.append(candidate)

    for seed in contours:
        examine(seed, "existing_edges")
    used_search = bool(search and not accepted)
    if used_search:
        canny = cv2.Canny(smooth, canny_low, canny_high)
        edges = cv2.morphologyEx(canny, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=close_iter)
        if keep_images:
            debug["dbg"].update(edges0=canny, edges2_close=edges)
        nested, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for candidate in nested:
            examine(candidate, "nested_edges")
        # Both contour hierarchies are represented by RETR_LIST. Evaluating a
        # small threshold bank also recovers a plate enclosed inside a frit blob.
        otsu, _ = cv2.threshold(smooth, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        thresholds = sorted({int(otsu), *[int(v) for v in np.percentile(smooth, [25, 50, 75])]})
        for threshold in thresholds:
            _t, binary = cv2.threshold(smooth, threshold, 255, cv2.THRESH_BINARY)
            nested, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            for candidate in nested:
                examine(candidate, "intensity")
    accepted.sort(key=lambda candidate: candidate["score"], reverse=True)
    debug.update(ok=bool(accepted), reason="ok" if accepted else "no_plausible_baseplate", rejection_counts=dict(rejected), used_search=used_search, accepted=len(accepted))
    return accepted, debug
