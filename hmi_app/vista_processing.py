"""Recipe-aware controls and stage descriptions for the Calibration process view."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any


@dataclass(frozen=True)
class ProcessingControl:
    key: str
    title: str
    minimum: float
    maximum: float
    step: float
    default: float
    stage: str
    guide: str
    unit: str = ""

    def value(self, config: dict[str, Any]) -> float:
        value = float(config.get(self.key, self.default))
        if not isfinite(value):
            raise ValueError(f"{self.title} must be a finite number")
        if self.key == "frit_close_ksize":
            return (int(value) | 1) if value > 0 else 0
        if self.key.endswith("_ksize"):
            return max(self.minimum, int(value) | 1)
        return value

    def adjusted(self, value: float) -> float:
        if not isfinite(value):
            raise ValueError(f"{self.title} must be a finite number")
        lower = min(self.minimum, self.default)
        upper = max(self.maximum, self.default)
        if not lower <= value <= upper:
            raise ValueError(f"{self.title} is outside the adjustment range")
        if self.key == "frit_close_ksize":
            return 0 if value < 2 else max(3, int(value) | 1)
        return round(self.minimum + round((value - self.minimum) / self.step) * self.step, 4)


LEGACY_BASE = (
    ProcessingControl("canny_low", "Edge linking threshold", 0, 255, 1, 50, "base_edges",
                      "Lower it to connect faint edges to strong ones. Raise it when scratches or texture branch off the plate rim. Start with changes of 5–10; keep it below the strong-edge threshold."),
    ProcessingControl("canny_high", "Strong-edge threshold", 1, 255, 1, 120, "base_edges",
                      "Sets which gradients start an edge. Lower it if the rim disappears; raise it if glare and background edges compete. Look for an unbroken rim, not the most white pixels."),
    ProcessingControl("blur_ksize", "Baseplate smoothing", 3, 31, 2, 5, "base_blur",
                      "Increase one step to smooth speckles. Decrease it if corners get soft or narrow plate edges disappear.", "px"),
    ProcessingControl("clahe_clip", "Local contrast boost", 0.1, 10, 0.1, 1.5, "base_contrast",
                      "Raises contrast locally before finding edges. Increase slightly for a flat-looking rim; decrease if dust, reflections or print become as sharp as the rim."),
    ProcessingControl("dilate_iter", "Edge thickening", 0, 10, 1, 1, "base_dilated",
                      "Each pass thickens the edges. Add one to link broken strokes; back off if the rim merges with nearby marks."),
    ProcessingControl("close_iter", "Edge gap closing", 0, 10, 1, 1, "base_closed",
                      "Bridges short breaks after thickening. Add one pass if the outline is split; reduce it when gaps close between unrelated objects."),
    ProcessingControl("contrast_min", "Minimum candidate contrast", 0, 100, 0.5, 6, "detections",
                      "Rejects contours that blend into their surroundings. Raise it to reject weak false picks; lower it if the correct contour is rejected. The detector also tries a relaxed contrast gate."),
)

RECTANGULAR_BASE = (
    ProcessingControl("rectangular_canny_low", "Rectangle edge linking threshold", 0, 255, 1, 35, "base_edges",
                      "Lower it if faint sections of the rim break; raise it if frit dots connect to the rim. Keep it below the strong-edge threshold. This affects the edge search, not the separate intensity search."),
    ProcessingControl("rectangular_canny_high", "Rectangle strong-edge threshold", 1, 255, 1, 100, "base_edges",
                      "Raise it to suppress weak edge starts; lower it if the rim is missing. A good edge image shows the four sides without surrounding clutter. Intensity candidates are checked separately."),
    ProcessingControl("rectangular_blur_ksize", "Rectangle smoothing", 3, 31, 2, 3, "base_blur",
                      "Smooths the image after the fixed median filter. Increase one step to suppress fine texture; decrease if the rim or corners fade. This also affects the intensity search and side checks.", "px"),
    ProcessingControl("rectangular_close_iter", "Rectangle edge gap closing", 0, 10, 1, 1, "base_closed",
                      "Adds closing passes to bridge breaks in the edge search. Reduce it if the rim joins another object. Intensity candidates may still find the plate when the edge search does not."),
    ProcessingControl("rectangular_side_contrast_min", "Minimum side contrast", 1, 100, 0.5, 8, "detections",
                      "Sets how strong the brightness change must be along each rectangle side. Raise it when glare or print passes as a plate; lower it if a real, dim side is repeatedly rejected."),
)

DARK_NOTCH = (
    ProcessingControl("notch_blur_ksize", "Notch smoothing", 7, 81, 2, 7, "notch_detail",
                      "Increase one step to soften the printed dots before thresholding. Decrease if the real notch boundary moves or its corners round off.", "px"),
    ProcessingControl("notch_threshold_bias", "Dark-region cutoff bias", -80, 80, 1, 0, "notch_raw_mask",
                      "Adds to the automatic brightness cutoff. Raise it to include lighter pixels and grow the white region; lower it if the mask spills onto background or glare."),
    ProcessingControl("notch_close_ksize", "Close gaps in notch mask", 3, 81, 2, 3, "notch_clean_mask",
                      "Increase if the notch mask has small gaps. Decrease if the mask joins nearby dark areas or fitted walls shift.", "px"),
    ProcessingControl("notch_open_ksize", "Remove speckles from notch mask", 3, 81, 2, 3, "notch_clean_mask",
                      "Increase if small isolated white blobs survive. Decrease if a thin section of the real notch disappears.", "px"),
)

FRIT_NOTCH = (
    ProcessingControl("notch_blur_ksize", "Frit detail scale", 15, 81, 2, 15, "notch_detail",
                      "Sets the size of the local filters that highlight the printed dot pattern. Increase if larger dots fade; decrease if broader shadows and reflections dominate the response.", "px"),
    ProcessingControl("frit_threshold_bias", "Frit dot cutoff bias", -30, 60, 1, 0, "notch_raw_mask",
                      "Raise it to keep only stronger dots; lower it if parts of the print field disappear. Look for dots across the whole notch without unrelated texture."),
    ProcessingControl("frit_close_ksize", "Frit envelope gap closing", 0, 81, 1, 0, "notch_clean_mask",
                      "At 0 the filter sizes itself from dot spacing. Increase the manual kernel if the envelope splits; reduce it or return to Auto if separate regions merge.", "px"),
)

LEGACY_BANDS = (
    ProcessingControl("notch_bottom_band_frac", "Fallback bottom band", 0.05, 0.80, 0.01, 0.35, "notch_legacy_bands",
                      "Only used when legacy edge fitting runs. Increase to admit more bottom-edge points; decrease if points from curved walls pull the bottom line off the real edge."),
    ProcessingControl("notch_side_band_frac", "Fallback side bands", 0.05, 0.80, 0.01, 0.35, "notch_legacy_bands",
                      "Only used when legacy edge fitting runs. Increase to reach inward for wall points; decrease if center clutter or the bottom edge pulls the fitted walls away."),
)

ROI_PADDING = ProcessingControl("rotated_roi_bbox_pad", "Baseplate search padding", 0, 200, 1, 8, "base_roi",
                                "Adds pixels to the search box around the predicted plate. Increase if a correctly fitted notch leaves part of the plate cropped; decrease to keep distracting edges out. Requires a valid notch-relative ROI.", "px")


def control_groups(config: dict[str, Any]) -> list[tuple[str, tuple[ProcessingControl, ...]]]:
    rectangular = config.get("baseplate_candidate_mode") == "rectangular"
    frit = str(config.get("notch_segmentation_mode", "dark_region")).strip().lower() == "frit_envelope"
    staged = bool(config.get("setup_required"))
    base = RECTANGULAR_BASE if rectangular else tuple(
        control for control in LEGACY_BASE if control.key != "clahe_clip" or config.get("use_clahe", True)
    )
    groups = [("Baseplate · Rectangle" if rectangular else "Baseplate · Legacy", base)]
    if staged or config.get("inner_border_lines"):
        if config.get("prefer_dark_region", True):
            groups.append(("Glass notch · Frit" if frit else "Glass notch · Dark region", FRIT_NOTCH if frit else DARK_NOTCH))
        if not staged and not frit and config.get("prefer_solid_edge", True):
            groups.append(("Glass notch · Edge fallback", LEGACY_BANDS))
    if not staged and config.get("expected_notch_frame"):
        groups.append(("Baseplate search area", (ROI_PADDING,)))
    return groups


def process_stages(config: dict[str, Any]) -> list[dict[str, str]]:
    frit = str(config.get("notch_segmentation_mode", "dark_region")).strip().lower() == "frit_envelope"
    groups = dict(control_groups(config))
    stages = [
        ("detections", "Fitted detections", "Check that the notch fits the actual glass and the green baseplate outline follows the real metal rim."),
        ("base_roi", "Baseplate search crop", "The initial search area. Keep the entire plate in view without unnecessary background."),
        ("base_gray", "Baseplate grayscale", "Brightness in the window the detector processed. Legacy search can use a larger fallback window."),
    ]
    if "Baseplate · Legacy" in groups:
        stages.append(("base_contrast", "Baseplate contrast", "Look for a distinct metal rim without boosting glare or background texture."))
    stages.extend([
        ("base_blur", "Baseplate smoothing", "The filtered brightness image used before edge detection."),
        ("base_edges", "Baseplate Canny edges", "White marks are edge pixels. Look for a continuous rim and little background clutter."),
    ])
    if "Baseplate · Legacy" in groups:
        stages.append(("base_dilated", "Baseplate thickened edges", "Edges after dilation. Broken strokes should connect without joining nearby marks."))
    stages.append(("base_closed", "Baseplate closed edges", "The edge mask after closing gaps, used to find contours. Rectangle search also checks intensity contours."))
    if "Glass notch · Frit" in groups or "Glass notch · Dark region" in groups:
        stages.extend([
            ("notch_gray", "Notch grayscale", "Brightness in the notch search crop."),
            ("notch_detail", "Frit detail response" if frit else "Notch smoothing", "The actual image used to separate the notch from its background."),
            ("notch_raw_mask", "Frit dot mask" if frit else "Notch threshold mask", "White pixels passed segmentation before the envelope or cleanup step."),
            ("notch_clean_mask", "Frit envelope" if frit else "Cleaned notch mask", "Look for one continuous region whose lower boundary follows the real notch."),
            ("notch_component", "Selected notch region", "The component used to fit the notch boundary. A selected region can still fail geometry validation."),
        ])
    if "Glass notch · Edge fallback" in groups:
        stages.extend([
            ("notch_legacy_edges", "Fallback notch edges", "Edge pixels from the legacy notch search. This step is skipped when the primary notch fit succeeds."),
            ("notch_legacy_bands", "Fallback fitting bands", "Only the white points inside these bands can enter the fallback line fits."),
        ])
    return [{"key": key, "title": title, "guide": guide} for key, title, guide in stages]
