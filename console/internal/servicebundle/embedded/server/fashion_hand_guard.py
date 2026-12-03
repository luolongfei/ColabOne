"""Automated hand age-proportion QC gate and multi-engine localized hand refiner.

Detects anatomically oversized, adult-proportioned, asymmetric, or malformed hands (especially on
child models) using lightweight CPU landmarking (MediaPipe 468-point FaceLandmarker for exact
forehead-to-chin facial height immune to hair/tiaras, 21-point HandLandmarker, and PoseLandmarker,
with BlazeFace / Solutions fallbacks), then refines hands via 2026 SOTA VLM-grounded engines:
1. Qwen-Image-Edit-2511 native Qwen2.5-VL-7B multimodal + SetLatentNoiseMask + DifferentialDiffusion
   aspect-adaptive face-contextual joint two-hand inpainting with wrist sleeve-cuff hard lock and
   bilateral symmetry enforcement (default SOTA).
2. FLUX.2-dev (32B) native ReferenceLatent + SetLatentNoiseMask + DifferentialDiffusion aspect-adaptive
   joint two-hand smooth-oval inpainting with wrist sleeve-cuff hard lock and bilateral symmetry.
3. MiniMax-H3-Image localized crop refinement (zero-extra-download option).
4. Audit-only metadata emission for local Go desktop 3rd-party API hand refinement
   (OpenAI native alpha-mask / Volcengine Seedream), keeping user API keys strictly on desktop.
"""

from __future__ import annotations

import importlib
import logging
import math
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    from .runtime import ColabOneCancelledError
except Exception:  # pragma: no cover

    class ColabOneCancelledError(RuntimeError):  # type: ignore[no-redef]
        pass


LOGGER = logging.getLogger("colabone.fashion_hand_guard")

COLABONE_HAND_GUARD_MODES: tuple[str, ...] = ("auto", "always", "off")
COLABONE_HAND_REFINER_ENGINES: tuple[str, ...] = (
    "colab_qwen_edit",
    "colab_flux2",
    "colab_minimax",
    "api_openai",
    "api_volcengine",
)
COLABONE_HAND_GUARD_MAX_HANDS_PER_SHOT = 2
COLABONE_HAND_REFINE_RESOLUTION = 1024
COLABONE_HAND_REFINE_MAX_ATTEMPTS = 3
COLABONE_HAND_REFINE_MIN_STEPS = 8
COLABONE_FLUX2_HAND_STEPS = 22
COLABONE_FLUX2_HAND_GUIDANCE = 4.5
COLABONE_QWEN_EDIT_HAND_STEPS = 24
COLABONE_QWEN_EDIT_HAND_CFG = 4.5
COLABONE_HAND_BILATERAL_MAX_ASYMMETRY = 0.18
COLABONE_HAND_ASSET_RETRY_COOLDOWN_S = 60.0

COLABONE_HAND_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
COLABONE_FACE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
COLABONE_FACE_DETECTOR_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)
COLABONE_POSE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
)


@dataclass(frozen=True)
class ColabOneHandThresholds:
    max_hand_to_face: float
    max_finger_to_palm: float
    max_area_to_face: float
    max_palm_to_face: float = 0.68
    face_landmarker_hand_to_face: float | None = None


# Calibrated against MediaPipe BlazeFace's face box (~0.75x crown-to-chin) AND 468-pt
# FaceLandmarker forehead-to-chin height (#10->#152, immune to tiaras/hair buns), paired
# with rotation-invariant 2D convex-hull hand area and palm-width-to-face checks.
COLABONE_HAND_GUARD_THRESHOLDS: dict[str, ColabOneHandThresholds] = {
    "kids_toddler": ColabOneHandThresholds(
        max_hand_to_face=0.88,
        max_finger_to_palm=0.86,
        max_area_to_face=0.58,
        max_palm_to_face=0.54,
        face_landmarker_hand_to_face=0.76,
    ),
    "kids_young": ColabOneHandThresholds(
        max_hand_to_face=0.94,
        max_finger_to_palm=0.88,
        max_area_to_face=0.66,
        max_palm_to_face=0.56,
        face_landmarker_hand_to_face=0.82,
    ),
    "kids_older": ColabOneHandThresholds(
        max_hand_to_face=1.04,
        max_finger_to_palm=0.94,
        max_area_to_face=0.78,
        max_palm_to_face=0.62,
        face_landmarker_hand_to_face=0.90,
    ),
    "kids_teen": ColabOneHandThresholds(
        max_hand_to_face=1.14,
        max_finger_to_palm=0.98,
        max_area_to_face=0.90,
        max_palm_to_face=0.68,
        face_landmarker_hand_to_face=1.00,
    ),
    "adult_female": ColabOneHandThresholds(
        max_hand_to_face=1.26,
        max_finger_to_palm=1.08,
        max_area_to_face=1.08,
        max_palm_to_face=0.74,
        face_landmarker_hand_to_face=1.10,
    ),
    "adult_male": ColabOneHandThresholds(
        max_hand_to_face=1.32,
        max_finger_to_palm=1.12,
        max_area_to_face=1.16,
        max_palm_to_face=0.78,
        face_landmarker_hand_to_face=1.16,
    ),
    "auto": ColabOneHandThresholds(
        max_hand_to_face=1.24,
        max_finger_to_palm=1.06,
        max_area_to_face=1.06,
        max_palm_to_face=0.74,
        face_landmarker_hand_to_face=1.08,
    ),
}


@dataclass(frozen=True)
class ColabOneFaceDetection:
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1 in pixels
    score: float = 1.0
    source: str = "detector"  # "face_landmarker" | "detector"

    @property
    def width(self) -> float:
        return max(0.0, self.bbox[2] - self.bbox[0])

    @property
    def height(self) -> float:
        return max(0.0, self.bbox[3] - self.bbox[1])

    @property
    def area(self) -> float:
        return self.width * self.height


@dataclass(frozen=True)
class ColabOneHandDetection:
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1 in pixels
    landmarks: tuple[tuple[float, float], ...] = ()
    palm_len: float = 0.0
    palm_width: float = 0.0
    middle_finger_len: float = 0.0
    hand_len: float = 0.0
    anatomical_area: float = 0.0
    handedness: str = ""
    score: float = 1.0

    @property
    def width(self) -> float:
        return max(0.0, self.bbox[2] - self.bbox[0])

    @property
    def height(self) -> float:
        return max(0.0, self.bbox[3] - self.bbox[1])

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def effective_area(self) -> float:
        """Rotation-invariant hand polygon area when landmarks exist; fallback to unpadded bbox estimate."""
        if self.anatomical_area > 0.0:
            return self.anatomical_area
        return self.area * 0.78

    @property
    def center(self) -> tuple[float, float]:
        return ((self.bbox[0] + self.bbox[2]) * 0.5, (self.bbox[1] + self.bbox[3]) * 0.5)


@dataclass(frozen=True)
class ColabOneHandIssue:
    hand: ColabOneHandDetection
    hand_to_face: float | None
    finger_to_palm: float | None
    area_to_face: float | None
    severity: float
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ColabOneHandAuditResult:
    detector_backend: str
    face: ColabOneFaceDetection | None
    hands: tuple[ColabOneHandDetection, ...]
    flagged: tuple[ColabOneHandIssue, ...]
    max_severity: float


@dataclass(frozen=True)
class ColabOneModelReferenceProfile:
    inferred_audience: str = "auto"
    ref_hand_to_face: float | None = None
    ref_area_to_face: float | None = None
    heads_tall: float | None = None
    torso_to_face: float | None = None
    shoulder_to_face: float | None = None
    wrist_drop_to_face: float | None = None
    detector_backend: str = "unavailable"
    reason: str = ""


@dataclass(frozen=True)
class ColabOneHandRefineOutcome:
    image_path: Path
    refined_count: int
    rolled_back_count: int
    detector_backend: str
    initial_flagged: int
    final_flagged: int
    polished_count: int = 0
    refiner_engine: str = ""
    hand_audit: dict[str, Any] | None = None


DetectorCallback = Callable[
    [Path],
    tuple[ColabOneFaceDetection | None, list[ColabOneHandDetection], str],
]

PoseDetectorCallback = Callable[
    [Path],
    tuple[list[tuple[float, float, float]], str],
]


def resolve_colabone_hand_guard_mode(value: Any) -> str:
    mode = str(value or "auto").strip().lower()
    if mode in COLABONE_HAND_GUARD_MODES:
        return mode
    return "auto"


def resolve_colabone_hand_refiner_engine(value: Any) -> str:
    engine = str(value or "colab_qwen_edit").strip().lower()
    if engine in COLABONE_HAND_REFINER_ENGINES:
        return engine
    if engine in ("flux2", "flux2_dev", "flux.2-dev"):
        return "colab_flux2"
    if engine in (
        "qwen_edit",
        "qwen_edit_2511",
        "qwen-image-edit-2511",
        "colab_flux_fill",
        "flux_fill",
        "flux1_fill",
        "flux.1-fill-dev",
    ):
        return "colab_qwen_edit"
    if engine in ("minimax", "minimax_h3"):
        return "colab_minimax"
    if engine in ("openai", "gpt_image"):
        return "api_openai"
    if engine in ("volcengine", "seedream"):
        return "api_volcengine"
    return "colab_qwen_edit"


def detect_colabone_hand_malformation(hand: ColabOneHandDetection) -> list[str]:
    """Detect severe finger fusion/crab-claw collapse or phalanx inversion from 21 hand landmarks."""
    if len(hand.landmarks) < 21:
        return []
    span = max(hand.hand_len, hand.width, hand.height)
    palm_ref = max(hand.palm_width, hand.palm_len * 0.72)
    if span < 48.0 or palm_ref < 14.0 or hand.palm_len < 10.0:
        return []

    reasons: list[str] = []
    pts = hand.landmarks
    is_open = hand.hand_len > hand.palm_len * 1.48

    # Check non-adjacent fingertip collapse on an open hand (e.g. fused 3-4 finger crab-claw).
    tips = (pts[8], pts[12], pts[16], pts[20])
    if is_open:
        non_adj_min = min(
            _dist2d(tips[0], tips[2]),
            _dist2d(tips[0], tips[3]),
            _dist2d(tips[1], tips[3]),
        )
        if non_adj_min < palm_ref * 0.14:
            reasons.append("malformed_fingers(collapsed_non_adjacent_tips)")
        else:
            max_tip_spread = max(
                _dist2d(tips[i], tips[j])
                for i in range(4)
                for j in range(i + 1, 4)
            )
            if hand.hand_len > hand.palm_len * 1.65 and max_tip_spread < palm_ref * 0.28:
                reasons.append("malformed_fingers(fused_finger_bundle)")

    # Check extreme pinky-vs-middle inversion on an open hand (anatomically impossible).
    # Require genuinely distinct intermediate pinky phalanx landmarks and compare direct
    # MCP-to-tip chord lengths so noisy or foreshortened PIP/DIP joints never false-alarm.
    pinky_seg_min = min(
        _dist2d(pts[17], pts[18]),
        _dist2d(pts[18], pts[19]),
        _dist2d(pts[19], pts[20]),
    )
    pinky_chord = _dist2d(pts[17], pts[20])
    middle_chord = _dist2d(pts[9], pts[12])
    if (
        is_open
        and pinky_seg_min >= 2.0
        and middle_chord >= 14.0
        and pinky_chord > middle_chord * 1.45
    ):
        reasons.append(
            f"malformed_fingers(pinky_gt_middle:{pinky_chord / middle_chord:.2f})"
        )
    return reasons


def serialize_colabone_hand_audit_meta(
    *,
    face: ColabOneFaceDetection | None,
    hands: tuple[ColabOneHandDetection, ...] | list[ColabOneHandDetection],
    audit: ColabOneHandAuditResult | None,
    image_size: tuple[int, int],
    model_audience: str,
    detector_backend: str,
    refiner_engine: str = "",
    refiner_pending: bool = False,
) -> dict[str, Any]:
    """Emit compact bounded JSON hand/face geometry metadata for Go Scheme B & Gallery refinement."""
    img_w = max(1, int(image_size[0]))
    img_h = max(1, int(image_size[1]))
    issue_by_hand: dict[int, ColabOneHandIssue] = {}
    if audit is not None:
        for iss in audit.flagged:
            issue_by_hand[id(iss.hand)] = iss

    hands_payload: list[dict[str, Any]] = []
    for hand in list(hands)[:4]:
        hx0, hy0, hx1, hy1 = hand.bbox
        entry: dict[str, Any] = {
            "bbox": [round(hx0, 1), round(hy0, 1), round(hx1, 1), round(hy1, 1)],
            "handedness": str(hand.handedness or ""),
            "hand_len": round(float(hand.hand_len), 1),
            "palm_width": round(float(hand.palm_width), 1),
        }
        if len(hand.landmarks) >= 21:
            entry["wrist"] = [
                round(float(hand.landmarks[0][0]), 1),
                round(float(hand.landmarks[0][1]), 1),
            ]
            kx = sum(float(hand.landmarks[i][0]) for i in (5, 9, 13, 17)) * 0.25
            ky = sum(float(hand.landmarks[i][1]) for i in (5, 9, 13, 17)) * 0.25
            if math.isfinite(kx) and math.isfinite(ky):
                entry["palm_center"] = [round(kx, 1), round(ky, 1)]
        iss = issue_by_hand.get(id(hand))
        if iss is not None:
            entry["flagged"] = True
            entry["severity"] = round(float(iss.severity), 3)
            if iss.hand_to_face is not None:
                entry["hand_to_face"] = round(float(iss.hand_to_face), 3)
            entry["reasons"] = list(iss.reasons)[:4]
        else:
            entry["flagged"] = False
            if face is not None and face.height >= 8.0:
                eff_len = hand.hand_len if hand.hand_len > 0 else max(hand.width, hand.height)
                entry["hand_to_face"] = round(float(eff_len / face.height), 3)
        hands_payload.append(entry)

    meta: dict[str, Any] = {
        "width": img_w,
        "height": img_h,
        "audience": str(model_audience or "auto"),
        "backend": str(detector_backend or "unknown"),
        "refiner_engine": str(refiner_engine or ""),
        "refiner_pending": bool(refiner_pending),
        "hands": hands_payload,
    }
    if face is not None:
        fx0, fy0, fx1, fy1 = face.bbox
        meta["face_bbox"] = [round(fx0, 1), round(fy0, 1), round(fx1, 1), round(fy1, 1)]
        meta["face_source"] = str(getattr(face, "source", "detector") or "detector")
    return meta


def resolve_colabone_hand_thresholds(
    model_audience: str,
    pose_body_type: str = "",
) -> ColabOneHandThresholds:
    from .fashion_tryon import resolve_colabone_effective_fashion_audience

    aud = resolve_colabone_effective_fashion_audience(model_audience, pose_body_type=pose_body_type)
    return COLABONE_HAND_GUARD_THRESHOLDS.get(aud, COLABONE_HAND_GUARD_THRESHOLDS["auto"])


def _dist2d(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _convex_hull_points(
    points: tuple[tuple[float, float], ...] | list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Compute counter-clockwise 2D convex hull vertices via Andrew's monotone chain."""
    unique_pts = sorted(
        set(
            (float(x), float(y))
            for x, y in points
            if math.isfinite(float(x)) and math.isfinite(float(y))
        )
    )
    if len(unique_pts) <= 2:
        return unique_pts

    def _cross(
        o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
    ) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in unique_pts:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)

    upper: list[tuple[float, float]] = []
    for p in reversed(unique_pts):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)

    return lower[:-1] + upper[:-1]


def _convex_hull_area(points: tuple[tuple[float, float], ...] | list[tuple[float, float]]) -> float:
    """Compute rotation-invariant 2D convex hull polygon area via Andrew's monotone chain."""
    hull = _convex_hull_points(points)
    if len(hull) < 3:
        return 0.0

    area2 = 0.0
    n = len(hull)
    for idx in range(n):
        x1, y1 = hull[idx]
        x2, y2 = hull[(idx + 1) % n]
        area2 += x1 * y2 - x2 * y1
    return abs(area2) * 0.5


def build_colabone_hand_detection_from_landmarks(
    landmarks: list[tuple[float, float]] | tuple[tuple[float, float], ...],
    *,
    handedness: str = "",
    score: float = 1.0,
) -> ColabOneHandDetection:
    """Compute anatomical palm length/width, middle-finger length, total span, hull area, and bbox."""
    raw_pts = [(float(x), float(y)) for x, y in landmarks]
    if not raw_pts or any(not (math.isfinite(x) and math.isfinite(y)) for x, y in raw_pts):
        return ColabOneHandDetection(bbox=(0.0, 0.0, 0.0, 0.0), handedness=handedness, score=score)
    pts = tuple(raw_pts)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    bw = max(1.0, x1 - x0)
    bh = max(1.0, y1 - y0)
    pad = max(4.0, max(bw, bh) * 0.08)
    bbox = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)

    palm_len = 0.0
    palm_width = 0.0
    middle_finger_len = 0.0
    hand_len = max(bw, bh)
    hull_area = _convex_hull_area(pts)
    if len(pts) >= 21:
        wrist = pts[0]
        middle_mcp = pts[9]
        palm_len = _dist2d(wrist, middle_mcp)
        # Knuckle-line width (index MCP 5 to pinky MCP 17) stays stable even when the palm tilts
        # toward/away from the camera and foreshortens wrist-to-MCP palm_len.
        palm_width = _dist2d(pts[5], pts[17])
        # Sum phalanx segments along the middle finger (9->10->11->12) so gently curled fingers
        # still report true anatomical finger length accurately.
        middle_finger_len = (
            _dist2d(pts[9], pts[10])
            + _dist2d(pts[10], pts[11])
            + _dist2d(pts[11], pts[12])
        )
        tip_dists = [_dist2d(wrist, pts[idx]) for idx in (4, 8, 12, 16, 20)]
        # Keep hand_len strictly rotation-invariant from wrist-to-tip / phalanx segments
        # (do not mix axis-aligned bw/bh, which splayed fingers can inflate).
        hand_len = max(max(tip_dists), palm_len + middle_finger_len * 0.85)
    else:
        palm_len = hand_len * 0.52
        middle_finger_len = hand_len * 0.44

    return ColabOneHandDetection(
        bbox=bbox,
        landmarks=pts,
        palm_len=palm_len,
        palm_width=palm_width,
        middle_finger_len=middle_finger_len,
        hand_len=hand_len,
        anatomical_area=hull_area,
        handedness=handedness,
        score=score,
    )


def evaluate_colabone_hand_proportions(
    face: ColabOneFaceDetection | None,
    hands: list[ColabOneHandDetection] | tuple[ColabOneHandDetection, ...],
    *,
    image_size: tuple[int, int],
    model_audience: str = "auto",
    guard_mode: str = "auto",
    pose_body_type: str = "",
    detector_backend: str = "unknown",
    ref_hand_to_face: float | None = None,
) -> ColabOneHandAuditResult:
    """Audit detected hands against age-appropriate anthropometric thresholds."""
    mode = resolve_colabone_hand_guard_mode(guard_mode)
    thresholds = resolve_colabone_hand_thresholds(model_audience, pose_body_type=pose_body_type)
    face_is_landmarker = (
        face is not None and getattr(face, "source", "detector") == "face_landmarker"
    )
    base_max_hand_to_face = (
        thresholds.face_landmarker_hand_to_face
        if (face_is_landmarker and thresholds.face_landmarker_hand_to_face is not None)
        else thresholds.max_hand_to_face
    )
    eff_max_hand_to_face = base_max_hand_to_face
    if (
        ref_hand_to_face is not None
        and math.isfinite(float(ref_hand_to_face))
        and 0.48 <= float(ref_hand_to_face) <= 1.15
    ):
        # Personalize upper hand-to-face limit to this exact model's measured baseline
        # with generous 26% perspective tolerance so genuine oversized hands are caught even
        # when smaller than generic tier ceilings while healthy hands never false-alarm.
        floor_limit = 0.72 if face_is_landmarker else 0.84
        eff_max_hand_to_face = min(
            base_max_hand_to_face,
            max(floor_limit, float(ref_hand_to_face) * 1.28),
        )

    img_w, img_h = max(1, int(image_size[0])), max(1, int(image_size[1]))
    min_hand_span = max(24.0, min(img_w, img_h) * 0.015)

    hand_tuple = tuple(hands)
    flagged: list[ColabOneHandIssue] = []

    for hand in hand_tuple:
        span = max(hand.width, hand.height, hand.hand_len)
        if span < min_hand_span:
            continue

        hand_to_face: float | None = None
        area_to_face: float | None = None
        palm_to_face: float | None = None
        if face is not None and face.height >= 8.0 and face.area >= 64.0:
            effective_len = hand.hand_len if hand.hand_len > 0 else max(hand.width, hand.height)
            hand_to_face = effective_len / face.height
            area_to_face = hand.effective_area / face.area
            if face.width >= 8.0 and hand.palm_width >= 4.0:
                palm_to_face = hand.palm_width / face.width

        finger_to_palm: float | None = None
        palm_denom = max(hand.palm_len, hand.palm_width * 0.92)
        if palm_denom >= 4.0 and hand.middle_finger_len >= 2.0:
            finger_to_palm = hand.middle_finger_len / palm_denom

        reasons: list[str] = []
        severity = 0.0

        if hand_to_face is not None and hand_to_face > eff_max_hand_to_face:
            excess = (hand_to_face - eff_max_hand_to_face) / eff_max_hand_to_face
            severity += excess * 1.6
            reasons.append(
                f"oversized_hand_vs_face({hand_to_face:.2f}>{eff_max_hand_to_face:.2f})"
            )

        if palm_to_face is not None and palm_to_face > thresholds.max_palm_to_face:
            excess = (palm_to_face - thresholds.max_palm_to_face) / thresholds.max_palm_to_face
            severity += excess * 1.35
            reasons.append(
                f"wide_palm_vs_face({palm_to_face:.2f}>{thresholds.max_palm_to_face:.2f})"
            )

        # Long sleeves covering the wrist on a genuinely compact side-viewed/hanging child hand
        # shorten palm_len and inflate finger_to_palm up to ~1.03-1.09 while keeping overall
        # hand area and palm width very small. Require truly compact length (<=0.92x), narrow
        # convex-hull area (<=0.38x), and narrow palm width (<=0.68x), and cap the relaxed
        # ratio tightly at <= 1.095 so adult-long fingers (e.g. f2p >= 1.11 or wider hands)
        # ALWAYS trigger with full severity.
        is_clearly_small_hand = (
            hand_to_face is not None
            and hand_to_face <= eff_max_hand_to_face * 0.92
            and area_to_face is not None
            and area_to_face <= thresholds.max_area_to_face * 0.38
            and (palm_to_face is None or palm_to_face <= thresholds.max_palm_to_face * 0.68)
        )
        eff_max_finger_to_palm = (
            min(thresholds.max_finger_to_palm * 1.24, 1.095)
            if is_clearly_small_hand
            else thresholds.max_finger_to_palm
        )
        if finger_to_palm is not None and finger_to_palm > eff_max_finger_to_palm:
            excess = (finger_to_palm - eff_max_finger_to_palm) / eff_max_finger_to_palm
            severity += excess * 1.1
            reasons.append(
                f"elongated_fingers({finger_to_palm:.2f}>{eff_max_finger_to_palm:.2f})"
            )

        if area_to_face is not None and area_to_face > thresholds.max_area_to_face:
            excess = (area_to_face - thresholds.max_area_to_face) / thresholds.max_area_to_face
            severity += excess * 0.5
            reasons.append(
                f"large_hand_area({area_to_face:.2f}>{thresholds.max_area_to_face:.2f})"
            )

        malformation_reasons = detect_colabone_hand_malformation(hand)
        if malformation_reasons:
            severity += 0.45 * len(malformation_reasons)
            reasons.extend(malformation_reasons)

        if mode == "always":
            if not reasons:
                reasons.append("always_refine")
            flagged.append(
                ColabOneHandIssue(
                    hand=hand,
                    hand_to_face=hand_to_face,
                    finger_to_palm=finger_to_palm,
                    area_to_face=area_to_face,
                    severity=max(severity, 0.05),
                    reasons=tuple(reasons),
                )
            )
        elif mode == "auto" and severity > 0.0:
            flagged.append(
                ColabOneHandIssue(
                    hand=hand,
                    hand_to_face=hand_to_face,
                    finger_to_palm=finger_to_palm,
                    area_to_face=area_to_face,
                    severity=severity,
                    reasons=tuple(reasons),
                )
            )

    flagged.sort(key=lambda item: item.severity, reverse=True)
    max_sev = flagged[0].severity if flagged else 0.0
    return ColabOneHandAuditResult(
        detector_backend=detector_backend,
        face=face,
        hands=hand_tuple,
        flagged=tuple(flagged),
        max_severity=max_sev,
    )


def compute_colabone_hand_refine_crop_box(
    image_size: tuple[int, int],
    hand_bbox: tuple[float, float, float, float],
    *,
    scale_factor: float = 2.8,
    min_side: int = 384,
) -> tuple[int, int, int, int]:
    """Compute a context-rich square crop box around the target hand clamped within image bounds."""
    img_w = max(1, int(image_size[0]))
    img_h = max(1, int(image_size[1]))
    hx0, hy0, hx1, hy1 = hand_bbox
    cx = (hx0 + hx1) * 0.5
    cy = (hy0 + hy1) * 0.5
    span = max(16.0, hx1 - hx0, hy1 - hy0)
    max_side = min(img_w, img_h)
    side = min(max_side, max(min(min_side, max_side), int(round(span * scale_factor))))
    half = side * 0.5

    x0 = int(round(cx - half))
    y0 = int(round(cy - half))
    x0 = max(0, min(img_w - side, x0))
    y0 = max(0, min(img_h - side, y0))
    x1 = min(img_w, x0 + side)
    y1 = min(img_h, y0 + side)
    return (x0, y0, x1, y1)


def _draw_rounded_hull_mask(
    mask_im,
    rel_points: list[tuple[float, float]],
    pad_px: float,
) -> bool:
    """Draw a Minkowski-sum rounded convex hull onto an L-mode mask image."""
    from PIL import ImageDraw

    hull = _convex_hull_points(rel_points)
    if not hull:
        return False
    draw = ImageDraw.Draw(mask_im)
    r = max(2.0, float(pad_px))
    if len(hull) >= 3:
        draw.polygon(hull, fill=255)
    n = len(hull)
    if n >= 2:
        stroke_w = max(4, int(round(r * 2.0)))
        for idx in range(n):
            p0 = hull[idx]
            p1 = hull[(idx + 1) % n]
            draw.line([p0, p1], fill=255, width=stroke_w)
    for px, py in hull:
        draw.ellipse((px - r, py - r, px + r, py + r), fill=255)
    return True


def prepare_colabone_hand_refine_input_crop(
    base_img,
    crop_box: tuple[int, int, int, int],
    hand: ColabOneHandDetection,
    *,
    face_bbox: tuple[float, float, float, float] | None = None,
    erase_oversized: bool = False,
):
    """Prepare the <Picture 1> crop passed into MiniMax-H3 localized hand refinement.

    When erase_oversized=True, softly neutralizes the oversized distal palm and finger polygon
    using boundary-diffused surrounding garment/background color while preserving the sleeve cuff,
    wrist attachment point, and any protected facial pixels. This breaks MiniMax-H3's tendency
    to copy giant adult hand silhouettes 1:1 from <Picture 1>.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    rgb_base = base_img.convert("RGB")
    x0, y0, x1, y1 = crop_box
    orig_crop = rgb_base.crop((x0, y0, x1, y1))
    crop_w, crop_h = orig_crop.size
    if not erase_oversized or crop_w < 32 or crop_h < 32:
        return orig_crop

    hx0, hy0, hx1, hy1 = hand.bbox
    span = max(16.0, hx1 - hx0, hy1 - hy0, hand.hand_len)
    erase_mask = Image.new("L", (crop_w, crop_h), 0)

    if len(hand.landmarks) >= 21:
        # Exclude wrist (index 0) from distal hull so the sleeve cuff and wrist attachment stay crisp.
        distal_rel = [
            (float(px) - x0, float(py) - y0)
            for px, py in hand.landmarks[1:]
            if math.isfinite(float(px)) and math.isfinite(float(py))
        ]
        pad_px = max(10.0, min(48.0, span * 0.14))
        _draw_rounded_hull_mask(erase_mask, distal_rel, pad_px)
        wx = float(hand.landmarks[0][0]) - x0
        wy = float(hand.landmarks[0][1]) - y0
        if math.isfinite(wx) and math.isfinite(wy):
            wrist_keep_r = max(6.0, min(36.0, max(hand.palm_len, span * 0.45) * 0.28))
            wdraw = ImageDraw.Draw(erase_mask)
            wdraw.ellipse(
                (wx - wrist_keep_r, wy - wrist_keep_r, wx + wrist_keep_r, wy + wrist_keep_r),
                fill=0,
            )
    else:
        edraw = ImageDraw.Draw(erase_mask)
        pad = max(6.0, span * 0.08)
        rx0 = max(2.0, (hx0 - pad) - x0)
        ry0 = max(2.0, (hy0 - pad) - y0)
        rx1 = min(crop_w - 2.0, (hx1 + pad) - x0)
        ry1 = min(crop_h - 2.0, (hy1 + pad) - y0)
        if rx1 > rx0 + 4.0 and ry1 > ry0 + 4.0:
            edraw.ellipse((rx0, ry0, rx1, ry1), fill=255)

    # Never erase any facial pixels when a hand sits near the chin, cheek, or ear.
    if face_bbox is not None:
        fx0, fy0, fx1, fy1 = face_bbox
        f_pad = max(6.0, (fx1 - fx0) * 0.04)
        rfx0 = max(0.0, (fx0 - f_pad) - x0)
        rfy0 = max(0.0, (fy0 - f_pad) - y0)
        rfx1 = min(float(crop_w), (fx1 + f_pad) - x0)
        rfy1 = min(float(crop_h), (fy1 + f_pad) - y0)
        if rfx1 > rfx0 + 2.0 and rfy1 > rfy0 + 2.0:
            fdraw = ImageDraw.Draw(erase_mask)
            fdraw.rectangle((rfx0, rfy0, rfx1, rfy1), fill=0)

    # Keep a clean outer frame margin un-erased so outer context always anchors boundaries.
    m = 4
    if crop_w > m * 2 and crop_h > m * 2:
        guard = Image.new("L", (crop_w, crop_h), 0)
        ImageDraw.Draw(guard).rectangle((m, m, crop_w - m, crop_h - m), fill=255)
        erase_mask = ImageChops.multiply(erase_mask, guard)

    # Check if meaningful area remains to erase.
    if sum(erase_mask.histogram()[128:]) < 16:
        return orig_crop

    # Perform outer-ring color estimation and coarse-to-fine boundary diffusion inside a compact
    # <=192px working buffer so large 1K-1.5K crops complete in <5ms on CPU (avoiding O(k^2)
    # full-resolution MaxFilter stalls) while erasing oversized finger contours cleanly.
    max_crop_dim = max(crop_w, crop_h)
    work_scale = min(1.0, 192.0 / float(max(1, max_crop_dim)))
    work_w = max(32, int(round(crop_w * work_scale)))
    work_h = max(32, int(round(crop_h * work_scale)))
    small_orig = orig_crop.resize((work_w, work_h), Image.Resampling.BILINEAR)
    small_mask = erase_mask.resize((work_w, work_h), Image.Resampling.BILINEAR)
    small_bin = small_mask.point(lambda v: 255 if v >= 32 else 0)

    ring_radius_full = max(12.0, min(48.0, span * 0.16))
    ring_px_small = max(3, min(15, int(round(ring_radius_full * work_scale))))
    ring_kernel = ring_px_small if ring_px_small % 2 == 1 else min(15, ring_px_small + 1)
    small_dilated = small_bin.filter(ImageFilter.MaxFilter(size=ring_kernel))
    small_ring = ImageChops.subtract(small_dilated, small_bin)
    if face_bbox is not None:
        fx0, fy0, fx1, fy1 = face_bbox
        sx = float(work_w) / float(crop_w)
        sy = float(work_h) / float(crop_h)
        rfx0 = max(0.0, (fx0 - x0) * sx)
        rfy0 = max(0.0, (fy0 - y0) * sy)
        rfx1 = min(float(work_w), (fx1 - x0) * sx)
        rfy1 = min(float(work_h), (fy1 - y0) * sy)
        if rfx1 > rfx0 + 1.0 and rfy1 > rfy0 + 1.0:
            ImageDraw.Draw(small_ring).rectangle((rfx0, rfy0, rfx1, rfy1), fill=0)

    small_orig_bytes = small_orig.tobytes()
    small_ring_bytes = small_ring.tobytes()
    small_total_px = work_w * work_h
    r_sum = g_sum = b_sum = cnt = 0
    for idx in range(small_total_px):
        if small_ring_bytes[idx] >= 128:
            off = idx * 3
            r_sum += small_orig_bytes[off]
            g_sum += small_orig_bytes[off + 1]
            b_sum += small_orig_bytes[off + 2]
            cnt += 1
    if cnt < 16:
        small_bin_bytes = small_bin.tobytes()
        for idx in range(small_total_px):
            if small_bin_bytes[idx] < 16:
                off = idx * 3
                r_sum += small_orig_bytes[off]
                g_sum += small_orig_bytes[off + 1]
                b_sum += small_orig_bytes[off + 2]
                cnt += 1
    fill_rgb = (
        int(round(r_sum / cnt)) if cnt > 0 else 210,
        int(round(g_sum / cnt)) if cnt > 0 else 210,
        int(round(b_sum / cnt)) if cnt > 0 else 215,
    )

    small_fill = Image.composite(
        Image.new("RGB", (work_w, work_h), fill_rgb),
        small_orig,
        small_bin,
    )
    for _ in range(5):
        blurred = small_fill.filter(ImageFilter.GaussianBlur(radius=6))
        small_fill = Image.composite(blurred, small_orig, small_bin)

    diffused_full = small_fill.resize((crop_w, crop_h), Image.Resampling.BICUBIC)
    soft_erase = erase_mask.filter(
        ImageFilter.GaussianBlur(radius=max(4, min(14, int(round(span * 0.04)))))
    )
    return Image.composite(diffused_full, orig_crop, soft_erase)


def build_minimax_h3_hand_refine_prompt(
    model_audience: str,
    issue: ColabOneHandIssue,
    *,
    pose_body_type: str = "",
    has_model_ref: bool = True,
    has_full_shot_ref: bool = False,
    erased_guide: bool = False,
    skin_polish_only: bool = False,
    target_hand_to_face: float | None = None,
) -> str:
    """Build a strictly localized hand-only refinement prompt for MiniMax-H3-Image."""
    from .fashion_tryon import (
        build_colabone_fashion_hand_age_guidance,
        is_colabone_pediatric_audience,
        resolve_colabone_effective_fashion_audience,
    )

    aud = resolve_colabone_effective_fashion_audience(model_audience, pose_body_type=pose_body_type)
    is_pediatric = is_colabone_pediatric_audience(aud)
    age_guidance = build_colabone_fashion_hand_age_guidance(aud, is_pose3d=False)

    next_pic = 2
    ref_clauses: list[str] = []
    full_shot_tok = ""
    if has_full_shot_ref:
        full_shot_tok = f"<Picture {next_pic}>"
        next_pic += 1
        ref_clauses.append(
            f"Use {full_shot_tok} strictly as the exact current-shot scale, face-to-hand proportion, "
            f"luminous facial skin-tone, garment fabric, and lighting reference for this exact photograph."
        )
    if has_model_ref:
        model_tok = f"<Picture {next_pic}>"
        next_pic += 1
        ref_clauses.append(
            f"Use {model_tok} strictly as the biological age, natural small hand anatomy, and skin-tone "
            f"reference for this exact model."
        )
    ref_clause_str = (" " + " ".join(ref_clauses)) if ref_clauses else ""

    scale_target_clause = ""
    if is_pediatric:
        if target_hand_to_face is not None and 0.52 <= target_hand_to_face <= 0.90:
            lo = max(0.58, target_hand_to_face * 0.94)
            hi = min(0.82, target_hand_to_face * 1.12)
            scale_target_clause = (
                f" Keep the hand strictly petite (total wrist-to-middle-fingertip length roughly "
                f"{lo:.2f}x to {hi:.2f}x of the child's face height"
                + (f" in {full_shot_tok}" if full_shot_tok else "")
                + ", visibly smaller than the child's face)."
            )
        else:
            scale_target_clause = (
                " Keep the hand strictly petite (total wrist-to-middle-fingertip length roughly 0.65x to "
                "0.76x of the child's face height"
                + (f" in {full_shot_tok}" if full_shot_tok else "")
                + ", visibly smaller than the child's face)."
            )

    baby_skin_clause = (
        " SKIN & EDGE QUALITY LOCK: Match the exact luminous, fair, creamy baby-soft diffused skin tone "
        "and silky smoothness of the child's face"
        + (f" in {full_shot_tok}" if full_shot_tok else "")
        + " seamlessly onto the wrist, back of the hand, palm, and all five fingers. "
        "Render soft plump child dimples and tiny delicate pale fingernails with ZERO 1-2px dark outline "
        "halos around fingers, ZERO harsh brown knuckle/thumb/palmar creases, ZERO bony tendons or veins, "
        "and ZERO darker or redder skin cast compared to the child's face."
        if is_pediatric
        else (
            " Match the natural skin luminosity and tone of the model's face cleanly onto the wrist and hand "
            "with soft natural edges, zero dark contour ringing, and zero rough artifacts."
        )
    )

    if skin_polish_only:
        return (
            "Localized high-resolution beauty and anatomy retouching of the zoomed hand region in <Picture 1>."
            f"{ref_clause_str} "
            "Keep EVERY pixel outside the hand itself (including the garment fabric, velvet/tulle texture, "
            "embroidery, sleeve cuff, background lighting, shadows, color temperature, and any visible edge "
            "of clothing or hair) 100% identical to <Picture 1>. "
            "Keep the exact petite hand size, wrist placement, and gentle finger pose of <Picture 1> unchanged, "
            "and refine ONLY the hand skin texture, soft contour edges, and micro-anatomy of the five fingers "
            f"(including natural visible thumb and delicate fingertips). {age_guidance}{scale_target_clause}"
            f"{baby_skin_clause} "
            "Preserve realistic soft natural lighting, crisp fabric texture around the hand, zero extra fingers, "
            "and zero text."
        )

    correction_hints: list[str] = []
    if any(r.startswith("oversized_hand_vs_face") or r.startswith("large_hand_area") for r in issue.reasons):
        correction_hints.append(
            "reduce the oversized palm, wrist, and finger scale down to natural age-matched proportions "
            "and cleanly reconstruct any uncovered sleeve cuff, fabric, or background where oversized "
            "fingers previously overlapped"
        )
    if any(r.startswith("elongated_fingers") for r in issue.reasons):
        correction_hints.append(
            "shorten and soften the overly long fingers into naturally proportioned age-accurate five fingers "
            "with a natural thumb"
        )
    if not correction_hints:
        correction_hints.append(
            "refine the hand anatomy, wrist transition, finger proportions, and smooth age-appropriate skin"
        )

    fix_summary = "; ".join(correction_hints)
    if erased_guide:
        return (
            "Localized high-resolution photograph reconstruction of the zoomed hand region in <Picture 1>."
            f"{ref_clause_str} "
            "In <Picture 1>, the softly smoothed patch extending from the intact sleeve cuff / wrist marks "
            "where an oversized hand was removed. Keep EVERY untouched pixel outside that smoothed patch "
            "(including the intact sleeve cuff, bodice velvet/tulle texture, sequins, gems, embroidery, "
            "background bokeh, lighting, and any visible hair or face edge) 100% identical to <Picture 1>. "
            "Paint a brand-new, noticeably SMALLER, anatomically authentic five-fingered hand emerging naturally "
            f"from the exact intact sleeve cuff / wrist in <Picture 1> ({fix_summary}), occupying only the "
            "compact inner portion near the wrist while seamlessly restoring the underlying garment fabric, "
            "tulle folds, or background across the rest of the smoothed area. "
            f"{age_guidance}{scale_target_clause}{baby_skin_clause} "
            "Ensure a natural visible thumb plus four gently relaxed proportional fingers, realistic soft "
            "natural lighting, crisp fabric around the hand, zero extra fingers, zero artifacts, and zero text."
        )

    return (
        "Localized high-resolution photograph retouching of the zoomed hand region in <Picture 1>."
        f"{ref_clause_str} "
        "Keep EVERY pixel outside the hand itself (including the garment fabric, velvet/tulle texture, "
        "embroidery, sleeve cuff, background lighting, shadows, color temperature, and any visible edge "
        "of clothing or hair) 100% identical to <Picture 1>. "
        f"Modify ONLY the hand, wrist, and five fingers in <Picture 1>: {fix_summary}. "
        f"{age_guidance}{scale_target_clause}{baby_skin_clause} "
        "Preserve natural finger pose direction, realistic soft studio lighting, crisp fabric around the hand, "
        "and soft natural age-appropriate skin texture with zero artifacts, zero extra fingers, and zero text."
    )


def compute_colabone_hand_asymmetry(
    hands: tuple[ColabOneHandDetection, ...] | list[ColabOneHandDetection],
) -> float:
    """Measure relative size mismatch between the two primary detected hands in a shot.

    Returns 0.0 when fewer than 2 hands are visible. For 2+ hands, returns
    ``abs(len_a - len_b) / max(1.0, min(len_a, len_b))`` using each hand's anatomical span
    so asymmetric one-child/one-adult hand pairs (e.g. > 0.18 mismatch) are reliably rejected.
    """
    spans = [
        float(h.hand_len if h.hand_len > 0.0 else max(h.width, h.height))
        for h in hands
        if max(h.hand_len, h.width, h.height) >= 12.0
    ]
    if len(spans) < 2:
        return 0.0
    spans.sort(reverse=True)
    a, b = spans[0], spans[1]
    return abs(a - b) / max(1.0, min(a, b))


def _clamp_square_crop(
    img_w: int,
    img_h: int,
    cx: float,
    cy: float,
    req_side: float,
    *,
    min_side: int = 512,
) -> tuple[int, int, int, int]:
    max_side = min(img_w, img_h)
    side = min(max_side, max(min(min_side, max_side), int(round(req_side))))
    x0 = max(0, min(img_w - side, int(round(cx - side * 0.5))))
    y0 = max(0, min(img_h - side, int(round(cy - side * 0.5))))
    return (x0, y0, min(img_w, x0 + side), min(img_h, y0 + side))


def _clamp_aspect_crop(
    img_w: int,
    img_h: int,
    cx: float,
    cy: float,
    req_w: float,
    req_h: float,
    *,
    min_side: int = 512,
    min_aspect: float = 0.62,
    max_aspect: float = 1.60,
) -> tuple[int, int, int, int]:
    """Clamp a rectangular crop box within image bounds while preserving healthy diffusion aspect ratios."""
    w = max(float(req_w), float(min(min_side, img_w)))
    h = max(float(req_h), float(min(min_side, img_h)))
    if h > 0.0 and (w / h) < min_aspect:
        w = h * min_aspect
    elif h > 0.0 and (w / h) > max_aspect:
        h = w / max_aspect
    iw = max(1, min(img_w, int(round(w))))
    ih = max(1, min(img_h, int(round(h))))
    x0 = max(0, min(img_w - iw, int(round(cx - iw * 0.5))))
    y0 = max(0, min(img_h - ih, int(round(cy - ih * 0.5))))
    return (x0, y0, min(img_w, x0 + iw), min(img_h, y0 + ih))


def compute_colabone_sota_render_size(
    crop_box: tuple[int, int, int, int],
    *,
    target_pixels: int = COLABONE_HAND_REFINE_RESOLUTION * COLABONE_HAND_REFINE_RESOLUTION,
    min_dim: int = 512,
    max_dim: int = 1408,
) -> tuple[int, int]:
    """Compute a 32-aligned ``(width, height)`` matching ``crop_box`` aspect ratio at ~1MP budget."""
    x0, y0, x1, y1 = crop_box
    cw = max(1, int(x1) - int(x0))
    ch = max(1, int(y1) - int(y0))
    if abs(cw - ch) <= max(cw, ch) * 0.04:
        side = max(min_dim, min(max_dim, int(round(math.sqrt(target_pixels) / 32.0)) * 32))
        return (side, side)
    aspect = max(0.55, min(1.80, float(cw) / float(ch)))
    rw = int(round(math.sqrt(float(target_pixels) * aspect) / 32.0)) * 32
    rh = int(round(math.sqrt(float(target_pixels) / aspect) / 32.0)) * 32
    rw = max(min_dim, min(max_dim, rw))
    rh = max(min_dim, min(max_dim, rh))
    return (rw, rh)


def compute_colabone_sota_hand_crop_box(
    image_size: tuple[int, int],
    hand_bboxes: list[tuple[float, float, float, float]] | tuple[tuple[float, float, float, float], ...],
    *,
    face_bbox: tuple[float, float, float, float] | None = None,
    min_hand_fraction: float = 0.095,
    fallback_scale: float = 3.2,
) -> tuple[tuple[int, int, int, int], bool]:
    """Compute an aspect-adaptive face-contextual crop covering 1 or 2 hands jointly whenever feasible.

    Returns ``(crop_box, includes_face)``. Supports portrait/landscape rectangular crops (aspect ratio
    clamped to [0.62, 1.60]) so vertical 3:4 half-body close-ups include BOTH the model's unmasked face
    and both hands in the same frame instead of dropping the face at a 1:1 square limit.
    """
    img_w = max(1, int(image_size[0]))
    img_h = max(1, int(image_size[1]))
    if not hand_bboxes:
        return (0, 0, img_w, img_h), face_bbox is not None

    spans = [max(16.0, b[2] - b[0], b[3] - b[1]) for b in hand_bboxes]
    min_span = min(spans)
    max_span = max(spans)
    hx0 = min(b[0] for b in hand_bboxes)
    hy0 = min(b[1] for b in hand_bboxes)
    hx1 = max(b[2] for b in hand_bboxes)
    hy1 = max(b[3] for b in hand_bboxes)

    pad_h = max_span * 0.45
    hands_ux0 = hx0 - pad_h
    hands_uy0 = hy0 - pad_h
    hands_ux1 = hx1 + pad_h
    hands_uy1 = hy1 + pad_h
    hands_req_w = max(hands_ux1 - hands_ux0, max_span * 2.8)
    hands_req_h = max(hands_uy1 - hands_uy0, max_span * 2.8)

    if face_bbox is not None:
        fx0, fy0, fx1, fy1 = face_bbox
        face_span = max(16.0, fx1 - fx0, fy1 - fy0)
        ux0 = min(hands_ux0, fx0 - face_span * 0.22)
        uy0 = min(hands_uy0, fy0 - face_span * 0.18)
        ux1 = max(hands_ux1, fx1 + face_span * 0.22)
        uy1 = max(hands_uy1, fy1 + face_span * 0.18)
        req_w = max(ux1 - ux0, hands_req_w)
        req_h = max(uy1 - uy0, hands_req_h)
        min_clamped = float(min(512, img_w, img_h))
        long_axis = max(req_w, req_h, min_clamped)
        if req_w <= img_w and req_h <= img_h and (min_span / max(1.0, long_axis)) >= min_hand_fraction:
            crop_box = _clamp_aspect_crop(
                img_w,
                img_h,
                (ux0 + ux1) * 0.5,
                (uy0 + uy1) * 0.5,
                req_w,
                req_h,
                min_side=512,
            )
            cx0, cy0, cx1, cy1 = crop_box
            includes_face = (
                fx0 >= cx0 - 16 and fy0 >= cy0 - 16 and fx1 <= cx1 + 16 and fy1 <= cy1 + 16
            )
            return crop_box, includes_face

    req_no_face_w = max(hands_ux1 - hands_ux0, max_span * fallback_scale)
    req_no_face_h = max(hands_uy1 - hands_uy0, max_span * fallback_scale)
    crop_box = _clamp_aspect_crop(
        img_w,
        img_h,
        (hands_ux0 + hands_ux1) * 0.5,
        (hands_uy0 + hands_uy1) * 0.5,
        req_no_face_w,
        req_no_face_h,
        min_side=512,
    )
    includes_face = False
    if face_bbox is not None:
        cx0, cy0, cx1, cy1 = crop_box
        fx0, fy0, fx1, fy1 = face_bbox
        includes_face = (
            fx0 >= cx0 - 16 and fy0 >= cy0 - 16 and fx1 <= cx1 + 16 and fy1 <= cy1 + 16
        )
    return crop_box, includes_face


def group_colabone_hands_for_joint_refine(
    image_size: tuple[int, int],
    issues: list[ColabOneHandIssue],
    *,
    face_bbox: tuple[float, float, float, float] | None = None,
    min_joint_fraction_with_face: float = 0.095,
    min_joint_fraction_no_face: float = 0.11,
) -> list[list[ColabOneHandIssue]]:
    """Cluster 2 target hands into ONE joint two-hand pass whenever both fit cleanly in one crop.

    Joint single-pass refinement eliminates sequential adult-hand cross-contamination, overlapping
    stitch ghosting between touching hands, and asymmetric one-child/one-adult failures.
    """
    if len(issues) <= 1:
        return [list(issues)] if issues else []

    img_w = max(1, int(image_size[0]))
    img_h = max(1, int(image_size[1]))
    bboxes = [iss.hand.bbox for iss in issues[:2]]
    spans = [max(16.0, b[2] - b[0], b[3] - b[1]) for b in bboxes]
    min_span = min(spans)
    max_span = max(spans)
    hx0 = min(b[0] for b in bboxes)
    hy0 = min(b[1] for b in bboxes)
    hx1 = max(b[2] for b in bboxes)
    hy1 = max(b[3] for b in bboxes)
    pad = max_span * 0.45
    req_hands_w = max((hx1 - hx0) + pad * 2.0, max_span * 2.8)
    req_hands_h = max((hy1 - hy0) + pad * 2.0, max_span * 2.8)

    min_clamped = float(min(512, img_w, img_h))
    can_joint = False
    if face_bbox is not None:
        fx0, fy0, fx1, fy1 = face_bbox
        face_span = max(16.0, fx1 - fx0, fy1 - fy0)
        ux0 = min(hx0 - pad, fx0 - face_span * 0.22)
        uy0 = min(hy0 - pad, fy0 - face_span * 0.18)
        ux1 = max(hx1 + pad, fx1 + face_span * 0.22)
        uy1 = max(hy1 + pad, fy1 + face_span * 0.18)
        req_all_w = max(ux1 - ux0, req_hands_w)
        req_all_h = max(uy1 - uy0, req_hands_h)
        long_all = max(req_all_w, req_all_h, min_clamped)
        if (
            req_all_w <= img_w
            and req_all_h <= img_h
            and (min_span / max(1.0, long_all)) >= min_joint_fraction_with_face
        ):
            can_joint = True
    long_hands = max(req_hands_w, req_hands_h, min_clamped)
    if (
        not can_joint
        and req_hands_w <= img_w
        and req_hands_h <= img_h
        and (min_span / max(1.0, long_hands)) >= min_joint_fraction_no_face
    ):
        can_joint = True

    if can_joint:
        return [list(issues[:2])]
    return [[iss] for iss in issues[:2]]


def compute_colabone_flux_fill_crop_box(
    image_size: tuple[int, int],
    hand_bbox: tuple[float, float, float, float],
    *,
    face_bbox: tuple[float, float, float, float] | None = None,
    min_hand_fraction: float = 0.12,
    fallback_scale: float = 3.2,
) -> tuple[int, int, int, int]:
    """Compatibility wrapper returning a face-contextual square crop box for a single hand."""
    crop_box, _ = compute_colabone_sota_hand_crop_box(
        image_size,
        [hand_bbox],
        face_bbox=face_bbox,
        min_hand_fraction=min_hand_fraction,
        fallback_scale=fallback_scale,
    )
    return crop_box


def _hand_wrist_palm_axis(
    hand: ColabOneHandDetection,
    crop_box: tuple[int, int, int, int],
) -> tuple[float, float, float, float, float] | None:
    """Return crop-local ``(wx, wy, ux, uy, plen)`` pointing from wrist #0 into the palm/knuckles."""
    if len(hand.landmarks) < 21:
        return None
    pts = hand.landmarks
    wx_raw, wy_raw = float(pts[0][0]), float(pts[0][1])
    knuckle_ids = (5, 9, 13, 17)
    kx_raw = sum(float(pts[i][0]) for i in knuckle_ids) * 0.25
    ky_raw = sum(float(pts[i][1]) for i in knuckle_ids) * 0.25
    if not all(math.isfinite(v) for v in (wx_raw, wy_raw, kx_raw, ky_raw)):
        return None
    dx = kx_raw - wx_raw
    dy = ky_raw - wy_raw
    plen = math.hypot(dx, dy)
    # Require a stable wrist-to-knuckle projection so heavily foreshortened hands pointing
    # straight toward the camera (tiny noisy plen vs wide palm) never slice the palm off.
    min_stable_plen = max(10.0, float(hand.palm_width) * 0.35)
    if plen < min_stable_plen:
        return None
    x0, y0, _, _ = crop_box
    return (wx_raw - x0, wy_raw - y0, dx / plen, dy / plen, plen)


def _build_hand_cuff_halfplane_keep(
    size: tuple[int, int],
    wx: float,
    wy: float,
    ux: float,
    uy: float,
    plen: float,
) -> Any:
    """Build an L-mode keep mask strictly 0 behind wrist #0 (sleeve cuff) and 255 forward on palm/fingers."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    crop_w, crop_h = size
    diag = math.hypot(float(crop_w), float(crop_h)) * 2.2
    px, py = -uy, ux  # perpendicular to palm forward axis

    def _halfplane_poly(offset: float) -> list[tuple[float, float]]:
        bx = wx + ux * offset
        by = wy + uy * offset
        return [
            (bx - px * diag, by - py * diag),
            (bx + px * diag, by + py * diag),
            (bx + px * diag + ux * diag, by + py * diag + uy * diag),
            (bx - px * diag + ux * diag, by - py * diag + uy * diag),
        ]

    soft_keep = Image.new("L", (crop_w, crop_h), 0)
    ImageDraw.Draw(soft_keep).polygon(_halfplane_poly(plen * 0.04), fill=255)
    cuff_blur = max(2, min(5, int(round(plen * 0.045))))
    soft_keep = soft_keep.filter(ImageFilter.GaussianBlur(radius=cuff_blur))

    # Hard cut behind -0.02 * plen so velvet/fabric sleeve cuffs are guaranteed 0 even after blur.
    hard_keep = Image.new("L", (crop_w, crop_h), 0)
    ImageDraw.Draw(hard_keep).polygon(_halfplane_poly(-plen * 0.02), fill=255)
    return ImageChops.multiply(soft_keep, hard_keep)


def _build_local_cuff_exclusion_keep(
    size: tuple[int, int],
    wx: float,
    wy: float,
    ux: float,
    uy: float,
    plen: float,
    palm_w: float,
) -> Any:
    """Build an L-mode mask that is 255 everywhere except a local sleeve-cuff box strictly behind wrist #0."""
    from PIL import Image, ImageDraw

    crop_w, crop_h = size
    keep = Image.new("L", (crop_w, crop_h), 255)
    px, py = -uy, ux
    lat_half = max(palm_w, plen) * 1.65
    back_depth = max(plen * 2.8, 120.0)
    front_cut = -plen * 0.02
    fx = wx + ux * front_cut
    fy = wy + uy * front_cut
    bx = wx - ux * back_depth
    by = wy - uy * back_depth
    poly = [
        (fx - px * lat_half, fy - py * lat_half),
        (fx + px * lat_half, fy + py * lat_half),
        (bx + px * lat_half, by + py * lat_half),
        (bx - px * lat_half, by - py * lat_half),
    ]
    ImageDraw.Draw(keep).polygon(poly, fill=0)
    return keep


def _build_cuff_locked_hands_oval_mask(
    size: tuple[int, int],
    crop_box: tuple[int, int, int, int],
    hands: list[ColabOneHandDetection] | tuple[ColabOneHandDetection, ...],
    *,
    expand_factor: float = 1.0,
    feather_radius: int = 0,
    lock_sleeve_cuffs: bool = True,
):
    """Build a smooth oval/bridge mask across 1-2 hands with per-hand wrist sleeve-cuff hard locking.

    Each hand's oval is feathered and clipped against its own wrist half-plane BEFORE unioning, so
    long-sleeve velvet/tulle cuffs behind wrist #0 stay strictly 0 (zero fake ruffle cuffs and zero
    blurred wrist halos) while palm, thumb, and all 5 fingers stay at full 255.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    x0, y0, x1, y1 = crop_box
    crop_w, crop_h = max(1, int(size[0])), max(1, int(size[1]))
    combined = Image.new("L", (crop_w, crop_h), 0)
    ovals: list[tuple[float, float, float, float]] = []
    bridge_anchors: list[tuple[float, float]] = []
    cuff_axes: list[tuple[float, float, float, float, float, float]] = []

    for hand in hands:
        hx0, hy0, hx1, hy1 = hand.bbox
        hw = max(16.0, hx1 - hx0)
        hh = max(16.0, hy1 - hy0)
        span = max(hw, hh, hand.hand_len)
        cx = ((hx0 + hx1) * 0.5) - x0
        cy = ((hy0 + hy1) * 0.5) - y0
        rx = min(max(hw, span * 0.74) * 0.72 * expand_factor, crop_w * 0.44)
        ry = min(max(hh, span * 0.74) * 0.72 * expand_factor, crop_h * 0.44)

        single = Image.new("L", (crop_w, crop_h), 0)
        ImageDraw.Draw(single).ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255)
        if feather_radius > 0:
            single = single.filter(ImageFilter.GaussianBlur(radius=feather_radius))

        axis = _hand_wrist_palm_axis(hand, crop_box) if lock_sleeve_cuffs else None
        if axis is not None:
            wx, wy, ux, uy, plen = axis
            cuff_keep = _build_hand_cuff_halfplane_keep((crop_w, crop_h), wx, wy, ux, uy, plen)
            single = ImageChops.multiply(single, cuff_keep)
            bridge_anchors.append((cx + ux * (plen * 0.08), cy + uy * (plen * 0.08)))
            cuff_axes.append((wx, wy, ux, uy, plen, max(hand.palm_width, plen * 0.72)))
        else:
            bridge_anchors.append((cx, cy))

        combined = ImageChops.lighter(combined, single)
        ovals.append((cx, cy, rx, ry))

    # Bridge narrow gap between two close/touching hands while respecting BOTH wrist cuff exclusions.
    if len(ovals) >= 2:
        c0x, c0y, r0x, r0y = ovals[0]
        c1x, c1y, r1x, r1y = ovals[1]
        dist = math.hypot(c1x - c0x, c1y - c0y)
        r_sum = max(r0x, r0y) + max(r1x, r1y)
        if dist <= r_sum * 1.32:
            bridge = Image.new("L", (crop_w, crop_h), 0)
            bridge_w = max(8, int(round(min(r0x, r0y, r1x, r1y) * 1.35)))
            ImageDraw.Draw(bridge).line(
                [bridge_anchors[0], bridge_anchors[1]], fill=255, width=bridge_w
            )
            if feather_radius > 0:
                bridge = bridge.filter(ImageFilter.GaussianBlur(radius=feather_radius))
            for wx, wy, ux, uy, plen, pw in cuff_axes:
                local_keep = _build_local_cuff_exclusion_keep(
                    (crop_w, crop_h), wx, wy, ux, uy, plen, pw
                )
                bridge = ImageChops.multiply(bridge, local_keep)
            combined = ImageChops.lighter(combined, bridge)

    return combined, ovals


def _draw_smooth_hands_oval_mask(
    mask_im,
    crop_box: tuple[int, int, int, int],
    hands: list[ColabOneHandDetection] | tuple[ColabOneHandDetection, ...],
    *,
    expand_factor: float = 1.0,
) -> list[tuple[float, float, float, float]]:
    """Draw cuff-locked smooth rounded ovals around 1 or 2 hands onto ``mask_im``."""
    from PIL import ImageChops

    built, ovals = _build_cuff_locked_hands_oval_mask(
        mask_im.size,
        crop_box,
        hands,
        expand_factor=expand_factor,
        feather_radius=0,
        lock_sleeve_cuffs=True,
    )
    merged = ImageChops.lighter(mask_im, built)
    mask_im.paste(merged)
    return ovals


def _diffuse_erased_region(
    orig_crop,
    erase_mask,
    *,
    crop_box: tuple[int, int, int, int],
    face_bbox: tuple[float, float, float, float] | None = None,
    span_px: float = 120.0,
):
    """Smoothly fill erase_mask using surrounding non-face outer-ring garment/background pixels."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    crop_w, crop_h = orig_crop.size
    if sum(erase_mask.histogram()[128:]) < 16:
        return orig_crop

    x0, y0, _, _ = crop_box
    max_crop_dim = max(crop_w, crop_h)
    work_scale = min(1.0, 192.0 / float(max(1, max_crop_dim)))
    work_w = max(32, int(round(crop_w * work_scale)))
    work_h = max(32, int(round(crop_h * work_scale)))
    small_orig = orig_crop.resize((work_w, work_h), Image.Resampling.BILINEAR)
    small_mask = erase_mask.resize((work_w, work_h), Image.Resampling.BILINEAR)
    small_bin = small_mask.point(lambda v: 255 if v >= 32 else 0)

    ring_radius_full = max(14.0, min(56.0, span_px * 0.18))
    ring_px_small = max(3, min(15, int(round(ring_radius_full * work_scale))))
    ring_kernel = ring_px_small if ring_px_small % 2 == 1 else min(15, ring_px_small + 1)
    small_dilated = small_bin.filter(ImageFilter.MaxFilter(size=ring_kernel))
    small_ring = ImageChops.subtract(small_dilated, small_bin)
    if face_bbox is not None:
        fx0, fy0, fx1, fy1 = face_bbox
        sx = float(work_w) / float(crop_w)
        sy = float(work_h) / float(crop_h)
        rfx0 = max(0.0, (fx0 - x0) * sx)
        rfy0 = max(0.0, (fy0 - y0) * sy)
        rfx1 = min(float(work_w), (fx1 - x0) * sx)
        rfy1 = min(float(work_h), (fy1 - y0) * sy)
        if rfx1 > rfx0 + 1.0 and rfy1 > rfy0 + 1.0:
            ImageDraw.Draw(small_ring).rectangle((rfx0, rfy0, rfx1, rfy1), fill=0)

    small_orig_bytes = small_orig.tobytes()
    small_ring_bytes = small_ring.tobytes()
    small_total_px = work_w * work_h
    r_sum = g_sum = b_sum = cnt = 0
    for idx in range(small_total_px):
        if small_ring_bytes[idx] >= 128:
            off = idx * 3
            r_sum += small_orig_bytes[off]
            g_sum += small_orig_bytes[off + 1]
            b_sum += small_orig_bytes[off + 2]
            cnt += 1
    if cnt < 16:
        small_bin_bytes = small_bin.tobytes()
        for idx in range(small_total_px):
            if small_bin_bytes[idx] < 16:
                off = idx * 3
                r_sum += small_orig_bytes[off]
                g_sum += small_orig_bytes[off + 1]
                b_sum += small_orig_bytes[off + 2]
                cnt += 1
    fill_rgb = (
        int(round(r_sum / cnt)) if cnt > 0 else 210,
        int(round(g_sum / cnt)) if cnt > 0 else 210,
        int(round(b_sum / cnt)) if cnt > 0 else 215,
    )

    small_fill = Image.composite(
        Image.new("RGB", (work_w, work_h), fill_rgb),
        small_orig,
        small_bin,
    )
    for _ in range(6):
        blurred = small_fill.filter(ImageFilter.GaussianBlur(radius=6))
        small_fill = Image.composite(blurred, small_orig, small_bin)

    diffused_full = small_fill.resize((crop_w, crop_h), Image.Resampling.BICUBIC)
    soft_erase = erase_mask.filter(
        ImageFilter.GaussianBlur(radius=max(4, min(14, int(round(span_px * 0.045)))))
    )
    return Image.composite(diffused_full, orig_crop, soft_erase)


def _apply_face_and_border_guards_to_mask(
    mask_l,
    *,
    img_size: tuple[int, int],
    crop_box: tuple[int, int, int, int],
    hand_bboxes: list[tuple[float, float, float, float]],
    face_bbox: tuple[float, float, float, float] | None = None,
    border_px: int = 6,
):
    """Hard-zero protected facial pixels and interior crop borders on an L-mode edit/stitch mask."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    x0, y0, x1, y1 = crop_box
    crop_w, crop_h = mask_l.size
    img_w, img_h = max(1, int(img_size[0])), max(1, int(img_size[1]))
    out_mask = mask_l

    if face_bbox is not None:
        fx0, fy0, fx1, fy1 = face_bbox
        overlaps_face = any(
            not (hb[2] < fx0 or hb[0] > fx1 or hb[3] < fy0 or hb[1] > fy1)
            for hb in hand_bboxes
        )
        prot_y1 = fy0 + (fy1 - fy0) * (0.80 if overlaps_face else 1.0)
        rfx0 = max(0.0, fx0 - x0)
        rfy0 = max(0.0, fy0 - y0)
        rfx1 = min(float(crop_w), fx1 - x0)
        rfy1 = min(float(crop_h), prot_y1 - y0)
        if rfx1 > rfx0 + 2.0 and rfy1 > rfy0 + 2.0:
            face_keep = Image.new("L", (crop_w, crop_h), 255)
            ImageDraw.Draw(face_keep).rectangle((rfx0, rfy0, rfx1, rfy1), fill=0)
            face_keep = face_keep.filter(ImageFilter.GaussianBlur(radius=3))
            inset = 4.0
            if rfx1 - rfx0 > inset * 2 and rfy1 - rfy0 > inset * 2:
                ImageDraw.Draw(face_keep).rectangle(
                    (rfx0 + inset, rfy0 + inset, rfx1 - inset, rfy1 - inset),
                    fill=0,
                )
            out_mask = ImageChops.multiply(out_mask, face_keep)

    m_l = border_px if x0 > 0 else 0
    m_t = border_px if y0 > 0 else 0
    m_r = border_px if x1 < img_w else 0
    m_b = border_px if y1 < img_h else 0
    if (m_l or m_t or m_r or m_b) and crop_w > (m_l + m_r + 8) and crop_h > (m_t + m_b + 8):
        border_keep = Image.new("L", (crop_w, crop_h), 0)
        ImageDraw.Draw(border_keep).rectangle((m_l, m_t, crop_w - m_r, crop_h - m_b), fill=255)
        border_keep = border_keep.filter(ImageFilter.GaussianBlur(radius=max(2, border_px // 2)))
        out_mask = ImageChops.multiply(out_mask, border_keep)

    return out_mask


def prepare_colabone_sota_hand_inpaint_inputs(
    base_img,
    crop_box: tuple[int, int, int, int],
    hands: list[ColabOneHandDetection] | tuple[ColabOneHandDetection, ...],
    *,
    face: ColabOneFaceDetection | None = None,
    proportion_flags: list[bool] | tuple[bool, ...] | None = None,
    mask_expand: float = 1.0,
    erase_flagged: bool = False,
):
    """Build ``(input_crop_rgb, diff_mask_l)`` for 2026 SOTA Qwen-Image-Edit-2511 / FLUX.2-dev hand inpainting.

    Key design (empirically verified on real 1728x2304 shots):
    - Uses per-hand cuff-locked smooth oval/bridge masks (0 behind wrist #0 so velvet/tulle sleeve
      cuffs NEVER get blurred or turn into fake white lace ruffles; full 255 across palms & fingers).
    - Default ``erase_flagged=False`` passes 100% crisp un-erased ``orig_crop`` into VLM /
      ReferenceLatent conditioning so zero blurry smudge fog pollutes the wrist boundary;
      SetLatentNoiseMask already replaces the masked hand latent with clean noise!
    - When ``erase_flagged=True`` (last-resort fallback attempt only), distal hand erasure is
      strictly clipped by the cuff-locked mask so sleeve cuffs remain 100% crisp.
    """
    from PIL import Image, ImageChops

    rgb_base = base_img.convert("RGB")
    x0, y0, x1, y1 = crop_box
    orig_crop = rgb_base.crop((x0, y0, x1, y1))
    crop_w, crop_h = orig_crop.size
    face_bbox = face.bbox if face is not None else None
    hand_list = list(hands)
    if crop_w < 32 or crop_h < 32 or not hand_list:
        return orig_crop, Image.new("L", (max(1, crop_w), max(1, crop_h)), 0)

    if proportion_flags is None:
        prop_flags = [True] * len(hand_list)
    else:
        prop_flags = [bool(f) for f in proportion_flags]
        while len(prop_flags) < len(hand_list):
            prop_flags.append(True)

    spans = [max(16.0, h.bbox[2] - h.bbox[0], h.bbox[3] - h.bbox[1], h.hand_len) for h in hand_list]
    max_span = max(spans)

    prop_hands = [h for h, is_p in zip(hand_list, prop_flags) if is_p]
    polish_hands = [h for h, is_p in zip(hand_list, prop_flags) if not is_p]

    # Step 1: Optional cuff-locked distal erasure ONLY when explicitly requested on stubborn fallback attempts.
    input_crop = orig_crop
    if prop_hands and erase_flagged:
        erase_mask, _ = _build_cuff_locked_hands_oval_mask(
            (crop_w, crop_h),
            crop_box,
            prop_hands,
            expand_factor=mask_expand,
            feather_radius=0,
            lock_sleeve_cuffs=True,
        )
        erase_mask = _apply_face_and_border_guards_to_mask(
            erase_mask,
            img_size=rgb_base.size,
            crop_box=crop_box,
            hand_bboxes=[h.bbox for h in hand_list],
            face_bbox=face_bbox,
            border_px=4,
        )
        input_crop = _diffuse_erased_region(
            orig_crop,
            erase_mask,
            crop_box=crop_box,
            face_bbox=face_bbox,
            span_px=max_span,
        )

    # Step 2: Build cuff-locked smooth DifferentialDiffusion mask (255 on flagged ovals, ~205 on polish-only).
    feather_r = max(6, min(20, int(round(max_span * 0.07))))
    diff_mask = Image.new("L", (crop_w, crop_h), 0)
    if prop_hands:
        prop_soft, _ = _build_cuff_locked_hands_oval_mask(
            (crop_w, crop_h),
            crop_box,
            prop_hands,
            expand_factor=mask_expand,
            feather_radius=feather_r,
            lock_sleeve_cuffs=True,
        )
        diff_mask = ImageChops.lighter(diff_mask, prop_soft)
    if polish_hands:
        polish_soft, _ = _build_cuff_locked_hands_oval_mask(
            (crop_w, crop_h),
            crop_box,
            polish_hands,
            expand_factor=0.96,
            feather_radius=feather_r,
            lock_sleeve_cuffs=True,
        )
        polish_capped = polish_soft.point(lambda v: int(round((v * 205.0) / 255.0)))
        diff_mask = ImageChops.lighter(diff_mask, polish_capped)

    diff_mask = _apply_face_and_border_guards_to_mask(
        diff_mask,
        img_size=rgb_base.size,
        crop_box=crop_box,
        hand_bboxes=[h.bbox for h in hand_list],
        face_bbox=face_bbox,
        border_px=6,
    )
    return input_crop, diff_mask


def prepare_colabone_flux_fill_hand_inputs(
    base_img,
    crop_box: tuple[int, int, int, int],
    hand: ColabOneHandDetection,
    *,
    face: ColabOneFaceDetection | None = None,
    model_audience: str = "auto",
    pose_body_type: str = "",
    is_proportion_issue: bool = True,
    use_3d_prior: bool = True,
    target_hand_to_face: float | None = None,
):
    """Compatibility wrapper forwarding to smooth-oval SOTA hand inpaint preparation."""
    del model_audience, pose_body_type, use_3d_prior, target_hand_to_face
    return prepare_colabone_sota_hand_inpaint_inputs(
        base_img,
        crop_box,
        [hand],
        face=face,
        proportion_flags=[bool(is_proportion_issue)],
        mask_expand=1.0,
    )


def build_sota_hand_inpaint_prompt(
    model_audience: str,
    issues: list[ColabOneHandIssue] | tuple[ColabOneHandIssue, ...],
    *,
    engine: str = "colab_qwen_edit",
    pose_body_type: str = "",
    includes_face_in_crop: bool = False,
    skin_polish_only: bool = False,
    compact_emphasis: bool = False,
    erased_guide: bool = False,
    target_hand_to_face: float | None = None,
) -> str:
    """Build a VLM-grounded localized hand inpainting prompt for Qwen-Image-Edit-2511 or FLUX.2-dev (32B)."""
    from .fashion_tryon import (
        is_colabone_pediatric_audience,
        resolve_colabone_effective_fashion_audience,
    )

    aud = resolve_colabone_effective_fashion_audience(model_audience, pose_body_type=pose_body_type)
    is_pediatric = is_colabone_pediatric_audience(aud)
    joint_two = len(issues) >= 2
    img_ref = "Picture 1" if engine == "colab_qwen_edit" else "this photograph"

    face_anchor = (
        f"Look directly at the model's visible face in {img_ref} as the exact ground-truth biological age, "
        "petite scale anchor, luminous skin tone, and soft studio lighting reference. "
        if includes_face_in_crop
        else f"Match the exact luminous skin tone, biological age scale, and soft studio lighting of {img_ref}. "
    )

    scale_hint = ""
    if is_pediatric:
        if target_hand_to_face is not None and 0.50 <= target_hand_to_face <= 0.86:
            lo = max(0.55, target_hand_to_face * 0.90)
            hi = min(0.76, target_hand_to_face * 1.06)
            scale_hint = (
                f" Keep total wrist-to-middle-fingertip length strictly compact ({lo:.2f}x to {hi:.2f}x of "
                "the child's face height, visibly smaller than the child's face)."
            )
        else:
            scale_hint = (
                " Keep total wrist-to-middle-fingertip length strictly compact (roughly 0.60x to 0.72x of "
                "the child's face height, visibly smaller than the child's face)."
            )

    hand_noun = "BOTH left and right hands" if joint_two else "the hand"
    cuff_noun = "both sleeve cuffs" if joint_two else "the sleeve cuff"

    if aud == "kids_toddler":
        age_hand_desc = (
            f"tiny, softly rounded 1-to-3-year-old toddler {'hands' if joint_two else 'hand'} emerging delicately "
            f"from {cuff_noun}, with compact plump narrow palms, five short chubby toddler fingers on each hand, "
            "natural thumbs, tiny pale delicate fingernails, and velvety luminous creamy baby-soft skin free of "
            "bony knuckles, deep palm creases, veins, or dark outline halos"
        )
    elif aud == "kids_young":
        age_hand_desc = (
            f"petite, softly rounded 3-to-6-year-old young child {'hands' if joint_two else 'hand'} emerging "
            f"delicately from {cuff_noun}, with compact narrow palms, five short naturally tapered child fingers "
            "on each hand, natural thumbs, tiny smooth pale fingernails, and silky fair baby-soft skin free of "
            "prominent knuckles, deep adult palmar creases, tendons, veins, or dark finger outlines"
        )
    elif aud == "kids_older":
        age_hand_desc = (
            f"petite, youthful 7-to-12-year-old child {'hands' if joint_two else 'hand'} emerging naturally from "
            f"{cuff_noun}, with slender compact palms, five natural short-to-medium child fingers on each hand, "
            "natural thumbs, clean fingernails, and smooth soft young skin free of rough adult texture or dark outlines"
        )
    elif aud == "kids_teen":
        age_hand_desc = (
            f"slender youthful teenage {'hands' if joint_two else 'hand'} emerging naturally from {cuff_noun} "
            "with five anatomically accurate relaxed fingers, natural thumbs, and smooth young skin"
        )
    elif aud == "adult_male":
        age_hand_desc = (
            f"naturally proportioned adult male {'hands' if joint_two else 'hand'} emerging cleanly from "
            f"{cuff_noun} with five anatomically accurate relaxed fingers, natural thumbs, and authentic skin texture"
        )
    else:
        age_hand_desc = (
            f"graceful, naturally proportioned adult female {'hands' if joint_two else 'hand'} emerging cleanly "
            f"from {cuff_noun} with five anatomically accurate slender fingers, natural thumbs, and smooth skin"
        )

    cuff_pose_lock = (
        f" SLEEVE CUFF & NATURAL POSE LOCK: Preserve the exact original fabric, color, hem edge, and crisp boundary "
        f"of {cuff_noun} 100% untouched; NEVER invent extra white lace, tulle ruffles, mesh trim, mist, or glowing "
        "halos around the wrist or cuff; keep fingers gently relaxed in a natural resting posture matching the pose "
        "(NEVER stiffly splayed forward-facing flat palms)."
    )

    symmetry_clause = (
        " BILATERAL SYMMETRY LOCK (CRITICAL): Render BOTH left and right hands at STRICTLY IDENTICAL, "
        "symmetrically matched proportions, palm width, finger length, and luminous skin tone, NEVER making "
        "one hand larger or more adult than the other."
        if joint_two
        else ""
    )

    compact_clause = (
        " Make the hand(s) noticeably smaller and more compact close to the sleeve cuff(s), leaving generous "
        "cleanly restored garment fabric, tulle folds, or studio backdrop around the fingertips."
        if compact_emphasis and not skin_polish_only
        else ""
    )

    if skin_polish_only:
        return (
            f"Localized surgical beauty and anatomy retouching of {hand_noun} inside the masked region of {img_ref}. "
            f"{face_anchor}"
            f"Keep EVERY pixel outside {hand_noun} (face, hair, clothing fabric, tulle, embroidery, sleeve cuffs, "
            f"lighting, shadows, and background) 100% pixel-identical to {img_ref}. "
            f"Refine {hand_noun} into {age_hand_desc} while keeping the exact petite hand size and relaxed pose."
            f"{scale_hint}{cuff_pose_lock}{symmetry_clause} "
            "Photorealistic editorial studio lens focus, zero extra or fused fingers, zero dark contour halos, zero text."
        )

    region_intro = (
        f"Inside the softly smoothed area below {cuff_noun}, paint brand-new {age_hand_desc}"
        if erased_guide
        else f"Inside the masked region below {cuff_noun}, replace the oversized hand(s) with brand-new {age_hand_desc}"
    )

    return (
        f"Localized surgical studio photography inpainting strictly inside the masked region of {img_ref}. "
        f"{face_anchor}"
        f"Keep EVERY pixel outside the masked region (face, expression, hair, dress bodice, velvet/tulle texture, "
        f"embroidery, sleeve cuffs, background bokeh, and studio lighting) 100% identical to {img_ref}. "
        f"{region_intro}, and seamlessly reconstruct authentic underlying garment fabric, tulle pleats, or studio "
        f"backdrop across every uncovered area around the smaller hands.{scale_hint}{compact_clause}"
        f"{cuff_pose_lock}{symmetry_clause} "
        "Natural relaxed pose, crisp authentic surrounding clothing texture, photorealistic editorial photography, "
        "zero extra or fused fingers, zero adult hand wrinkles, zero dark outline halos, zero text."
    )


def build_flux2_dev_hand_inpaint_workflow(
    *,
    crop_image_name: str,
    mask_image_name: str,
    prompt_text: str,
    flux2_dit: str,
    flux2_clip: str,
    flux2_vae: str,
    steps: int = COLABONE_FLUX2_HAND_STEPS,
    guidance: float = COLABONE_FLUX2_HAND_GUIDANCE,
    seed: int = 42,
    resolution: int = COLABONE_HAND_REFINE_RESOLUTION,
    width: int | None = None,
    height: int | None = None,
    filename_prefix: str = "colabone_flux2_hand",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 FLUX.2-dev (32B) + ReferenceLatent + DifferentialDiffusion hand inpaint graph."""
    safe_steps = max(12, min(32, int(steps)))
    safe_guidance = max(2.0, min(8.0, float(guidance)))
    safe_seed = int(seed) % 2_147_483_648
    aligned_w = max(512, min(1536, (int(width if width is not None else resolution) // 16) * 16))
    aligned_h = max(512, min(1536, (int(height if height is not None else resolution) // 16) * 16))
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": flux2_dit,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "DifferentialDiffusion",
            "inputs": {
                "model": ["1", 0],
                "strength": 1.0,
            },
        },
        "3": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": flux2_clip,
                "type": "flux2",
                "device": "default",
            },
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": flux2_vae,
            },
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["3", 0],
                "text": prompt_text,
            },
        },
        "6": {
            "class_type": "FluxGuidance",
            "inputs": {
                "conditioning": ["5", 0],
                "guidance": safe_guidance,
            },
        },
        "7": {
            "class_type": "LoadImage",
            "inputs": {
                "image": crop_image_name,
            },
        },
        "8": {
            "class_type": "VAEEncode",
            "inputs": {
                "pixels": ["7", 0],
                "vae": ["4", 0],
            },
        },
        "9": {
            "class_type": "ReferenceLatent",
            "inputs": {
                "conditioning": ["6", 0],
                "latent": ["8", 0],
            },
        },
        "10": {
            "class_type": "LoadImage",
            "inputs": {
                "image": mask_image_name,
            },
        },
        "11": {
            "class_type": "ImageToMask",
            "inputs": {
                "image": ["10", 0],
                "channel": "red",
            },
        },
        "12": {
            "class_type": "SetLatentNoiseMask",
            "inputs": {
                "samples": ["8", 0],
                "mask": ["11", 0],
            },
        },
        "13": {
            "class_type": "Flux2Scheduler",
            "inputs": {
                "steps": safe_steps,
                "width": aligned_w,
                "height": aligned_h,
            },
        },
        "14": {
            "class_type": "KSamplerSelect",
            "inputs": {
                "sampler_name": "euler",
            },
        },
        "15": {
            "class_type": "BasicGuider",
            "inputs": {
                "model": ["2", 0],
                "conditioning": ["9", 0],
            },
        },
        "16": {
            "class_type": "RandomNoise",
            "inputs": {
                "noise_seed": safe_seed,
            },
        },
        "17": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["16", 0],
                "guider": ["15", 0],
                "sampler": ["14", 0],
                "sigmas": ["13", 0],
                "latent_image": ["12", 0],
            },
        },
        "18": {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["17", 0],
                "vae": ["4", 0],
            },
        },
        "19": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["18", 0],
                "filename_prefix": filename_prefix,
            },
        },
    }


def build_qwen_edit_hand_inpaint_workflow(
    *,
    crop_image_name: str,
    mask_image_name: str,
    prompt_text: str,
    qwen_edit_dit: str,
    qwen_edit_clip: str,
    qwen_edit_vae: str,
    steps: int = COLABONE_QWEN_EDIT_HAND_STEPS,
    cfg: float = COLABONE_QWEN_EDIT_HAND_CFG,
    seed: int = 42,
    negative_prompt: str = "",
    filename_prefix: str = "colabone_qwen_hand",
) -> dict[str, Any]:
    """Build native ComfyUI v0.47.0 Qwen-Image-Edit-2511 VLM + DifferentialDiffusion hand inpaint graph."""
    safe_steps = max(12, min(36, int(steps)))
    safe_cfg = max(1.5, min(7.0, float(cfg)))
    safe_seed = int(seed) % 2_147_483_648
    neg_text = str(negative_prompt or "").strip() or (
        "fake white tulle or lace sleeve cuffs, extra wrist ruffles, glowing mist halo around wrist, "
        "blurred sleeve cuff, stiffly splayed flat palms, oversized adult hands on child, "
        "mismatched hand sizes, one big hand and one small hand, elongated adult fingers, "
        "extra fingers, fused fingers, deformed hands, bony knuckles, harsh dark finger outlines, "
        "blurry fabric, artifacts, text, watermark"
    )
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": qwen_edit_dit,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {
                "model": ["1", 0],
                "shift": 3.1,
            },
        },
        "3": {
            "class_type": "CFGNorm",
            "inputs": {
                "model": ["2", 0],
                "strength": 1.0,
                "pre_cfg": False,
            },
        },
        "4": {
            "class_type": "DifferentialDiffusion",
            "inputs": {
                "model": ["3", 0],
                "strength": 1.0,
            },
        },
        "5": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": qwen_edit_clip,
                "type": "qwen_image",
                "device": "default",
            },
        },
        "6": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": qwen_edit_vae,
            },
        },
        "7": {
            "class_type": "LoadImage",
            "inputs": {
                "image": crop_image_name,
            },
        },
        "8": {
            "class_type": "LoadImage",
            "inputs": {
                "image": mask_image_name,
            },
        },
        "9": {
            "class_type": "ImageToMask",
            "inputs": {
                "image": ["8", 0],
                "channel": "red",
            },
        },
        "10": {
            "class_type": "TextEncodeQwenImageEditPlus",
            "inputs": {
                "clip": ["5", 0],
                "vae": ["6", 0],
                "prompt": prompt_text,
                "image1": ["7", 0],
            },
        },
        "11": {
            "class_type": "TextEncodeQwenImageEditPlus",
            "inputs": {
                "clip": ["5", 0],
                "vae": ["6", 0],
                "prompt": neg_text,
                "image1": ["7", 0],
            },
        },
        "12": {
            "class_type": "FluxKontextMultiReferenceLatentMethod",
            "inputs": {
                "conditioning": ["10", 0],
                "reference_latents_method": "index_timestep_zero",
            },
        },
        "13": {
            "class_type": "FluxKontextMultiReferenceLatentMethod",
            "inputs": {
                "conditioning": ["11", 0],
                "reference_latents_method": "index_timestep_zero",
            },
        },
        "14": {
            "class_type": "VAEEncode",
            "inputs": {
                "pixels": ["7", 0],
                "vae": ["6", 0],
            },
        },
        "15": {
            "class_type": "SetLatentNoiseMask",
            "inputs": {
                "samples": ["14", 0],
                "mask": ["9", 0],
            },
        },
        "16": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["4", 0],
                "positive": ["12", 0],
                "negative": ["13", 0],
                "latent_image": ["15", 0],
                "seed": safe_seed,
                "steps": safe_steps,
                "cfg": safe_cfg,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        },
        "17": {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["16", 0],
                "vae": ["6", 0],
            },
        },
        "18": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["17", 0],
                "filename_prefix": filename_prefix,
            },
        },
    }


def _match_border_color(
    orig_crop,
    refined_crop,
    edit_mask_l,
):
    """Harmonize refined_crop RGB mean/std to orig_crop using only unmasked outer border pixels."""
    from PIL import Image

    orig_rgb = orig_crop.convert("RGB")
    ref_rgb = refined_crop.convert("RGB")
    if orig_rgb.size != ref_rgb.size:
        ref_rgb = ref_rgb.resize(orig_rgb.size, Image.Resampling.LANCZOS)

    w, h = orig_rgb.size
    mask_bytes = edit_mask_l.tobytes()
    orig_bytes = orig_rgb.tobytes()
    ref_bytes = ref_rgb.tobytes()

    # Sample border pixels where edit_mask == 0 (stride for fast CPU execution on 1K crops).
    total_px = w * h
    step = max(1, total_px // 25_000)
    sums_o = [0.0, 0.0, 0.0]
    sums_r = [0.0, 0.0, 0.0]
    sq_o = [0.0, 0.0, 0.0]
    sq_r = [0.0, 0.0, 0.0]
    count = 0

    for px_idx in range(0, total_px, step):
        if mask_bytes[px_idx] >= 8:
            continue
        off = px_idx * 3
        o0, o1, o2 = orig_bytes[off], orig_bytes[off + 1], orig_bytes[off + 2]
        r0, r1, r2 = ref_bytes[off], ref_bytes[off + 1], ref_bytes[off + 2]
        sums_o[0] += o0
        sums_o[1] += o1
        sums_o[2] += o2
        sums_r[0] += r0
        sums_r[1] += r1
        sums_r[2] += r2
        sq_o[0] += o0 * o0
        sq_o[1] += o1 * o1
        sq_o[2] += o2 * o2
        sq_r[0] += r0 * r0
        sq_r[1] += r1 * r1
        sq_r[2] += r2 * r2
        count += 1

    if count < 64:
        return ref_rgb

    luts: list[int] = []
    for ch in range(3):
        mean_o = sums_o[ch] / count
        mean_r = sums_r[ch] / count
        var_o = max(1.0, (sq_o[ch] / count) - mean_o * mean_o)
        var_r = max(1.0, (sq_r[ch] / count) - mean_r * mean_r)
        gain = math.sqrt(var_o / var_r)
        gain = max(0.88, min(1.12, gain))
        shift = max(-18.0, min(18.0, mean_o - mean_r * gain))
        for val in range(256):
            mapped = int(round(val * gain + shift))
            luts.append(max(0, min(255, mapped)))

    return ref_rgb.point(luts)


def stitch_colabone_refined_hands_patch(
    base_img,
    refined_patch,
    crop_box: tuple[int, int, int, int],
    hands: list[ColabOneHandDetection] | tuple[ColabOneHandDetection, ...],
    *,
    face_bbox: tuple[float, float, float, float] | None = None,
    mask_expand: float = 1.04,
):
    """Border-color-match and feather-stitch a single- or joint-two-hand refined patch back into base_img.

    Uses a smooth unified oval/capsule mask across all hands in the group (never double-overlapping
    two touching hands across separate stitch passes), harmonizes outer-border color ONCE, and
    hard-locks protected facial pixels and interior crop borders at alpha = 0.
    """
    from PIL import Image

    out_img = base_img.convert("RGB").copy()
    x0, y0, x1, y1 = crop_box
    hand_list = list(hands)
    if x1 <= x0 or y1 <= y0 or not hand_list:
        return out_img
    crop_w = x1 - x0
    crop_h = y1 - y0

    orig_crop = out_img.crop((x0, y0, x1, y1))
    resized_refined = refined_patch.convert("RGB").resize(
        (crop_w, crop_h), Image.Resampling.LANCZOS
    )

    hard_mask, _ = _build_cuff_locked_hands_oval_mask(
        (crop_w, crop_h),
        crop_box,
        hand_list,
        expand_factor=mask_expand,
        feather_radius=0,
        lock_sleeve_cuffs=True,
    )

    matched_refined = _match_border_color(orig_crop, resized_refined, hard_mask)

    min_dim = min(
        max(12.0, min(h.bbox[2] - h.bbox[0], h.bbox[3] - h.bbox[1]))
        for h in hand_list
    )
    feather_radius = max(6, min(28, int(round(min_dim * 0.14))))
    soft_mask, _ = _build_cuff_locked_hands_oval_mask(
        (crop_w, crop_h),
        crop_box,
        hand_list,
        expand_factor=mask_expand,
        feather_radius=feather_radius,
        lock_sleeve_cuffs=True,
    )
    soft_mask = _apply_face_and_border_guards_to_mask(
        soft_mask,
        img_size=out_img.size,
        crop_box=crop_box,
        hand_bboxes=[h.bbox for h in hand_list],
        face_bbox=face_bbox,
        border_px=max(4, min(12, feather_radius // 2)),
    )

    blended_crop = Image.composite(matched_refined, orig_crop, soft_mask)
    out_img.paste(blended_crop, (x0, y0))
    return out_img


def stitch_colabone_refined_hand_patch(
    base_img,
    refined_patch,
    crop_box: tuple[int, int, int, int],
    hand_bbox: tuple[float, float, float, float],
    face_bbox: tuple[float, float, float, float] | None = None,
    hand_landmarks: tuple[tuple[float, float], ...] | list[tuple[float, float]] | None = None,
):
    """Border-color-match and feather-stitch a single refined hand patch back into base_img.

    Guarantees:
    - Pixels outside the expanded hand oval stay 100% original.
    - Outer crop perimeter (for interior crop edges) stays alpha = 0 (zero rectangular seam).
    - Protected facial region stays alpha = 0 (zero face drift).
    """
    hand_obj = (
        build_colabone_hand_detection_from_landmarks(hand_landmarks)
        if hand_landmarks and len(hand_landmarks) >= 3
        else ColabOneHandDetection(bbox=hand_bbox)
    )
    # Respect caller's explicit hand_bbox while keeping landmark geometry available.
    if hand_obj.bbox != hand_bbox:
        hand_obj = ColabOneHandDetection(
            bbox=hand_bbox,
            landmarks=hand_obj.landmarks,
            palm_len=hand_obj.palm_len,
            palm_width=hand_obj.palm_width,
            middle_finger_len=hand_obj.middle_finger_len,
            hand_len=max(hand_obj.hand_len, hand_bbox[2] - hand_bbox[0], hand_bbox[3] - hand_bbox[1]),
            anatomical_area=hand_obj.anatomical_area,
        )
    return stitch_colabone_refined_hands_patch(
        base_img,
        refined_patch,
        crop_box,
        [hand_obj],
        face_bbox=face_bbox,
        mask_expand=1.04,
    )


class ColabOneFashionHandInspector:
    """Lightweight CPU face + hand + pose landmark inspector with MediaPipe Tasks & Solutions support."""

    def __init__(
        self,
        *,
        models_dir: Path | None = None,
        allow_download: bool = True,
        allow_auto_pip: bool = False,
        detector_fn: DetectorCallback | None = None,
        pose_detector_fn: PoseDetectorCallback | None = None,
    ) -> None:
        self.models_dir = Path(models_dir) if models_dir is not None else None
        self.allow_download = bool(allow_download)
        self.allow_auto_pip = bool(allow_auto_pip)
        self._detector_fn = detector_fn
        self._pose_detector_fn = pose_detector_fn
        self._lock = threading.Lock()
        self._pip_attempted = False
        self._mp_module: Any = None
        self._mp_checked = False
        self._tasks_hand_landmarker: Any = None
        self._tasks_face_landmarker: Any = None
        self._tasks_face_detector: Any = None
        self._tasks_pose_landmarker: Any = None
        self._tasks_failed = False
        self._tasks_pose_failed = False
        self._asset_retry_after: dict[str, float] = {}
        self._asset_repaired: set[str] = set()

    def _cache_dir(self, *, create: bool = False) -> Path:
        if self.models_dir is not None:
            base = self.models_dir / "colabone_hand_guard"
        else:
            base = Path.home() / ".cache" / "colabone_hand_guard"
        if create:
            base.mkdir(parents=True, exist_ok=True)
        return base

    @staticmethod
    def _check_cancel(cancel_check: Callable[[], None] | None) -> None:
        if cancel_check is not None:
            cancel_check()

    @staticmethod
    def _terminate_subprocess(proc: subprocess.Popen[Any]) -> None:
        try:
            if proc.poll() is not None:
                return
            if os.name != "nt":
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    return
                except OSError:
                    proc.terminate()
            else:
                proc.terminate()
            try:
                proc.wait(timeout=1.5)
                return
            except subprocess.TimeoutExpired:
                pass
            if os.name != "nt":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    return
                except OSError:
                    proc.kill()
            else:
                proc.kill()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                pass
        except OSError:
            pass

    @staticmethod
    def _extract_response_socket(resp: Any) -> Any:
        candidates = (
            getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None),
            getattr(getattr(resp, "raw", None), "_sock", None),
            getattr(resp, "_sock", None),
        )
        for sock in candidates:
            if sock is not None:
                return sock
        return None

    @staticmethod
    def _interrupt_socket(sock: Any) -> None:
        """Interrupt a blocking socket read from another thread without acquiring BufferedReader's lock."""
        if sock is None:
            return
        try:
            if hasattr(sock, "shutdown"):
                sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        # On Windows (Winsock2), shutdown(SHUT_RDWR) alone does not reliably wake a thread blocked
        # in recv(), and socket.close() is a no-op while SocketIO holds _io_refs > 0. Closing the
        # underlying Winsock handle via socket.socket._real_close() aborts recv() immediately
        # without touching SSLSocket._sslobj or BufferedReader's C mutex from another thread.
        if os.name == "nt":
            if isinstance(sock, socket.socket):
                try:
                    socket.socket._real_close(sock)
                    return
                except OSError:
                    pass
            try:
                if hasattr(sock, "close"):
                    sock.close()
            except OSError:
                pass

    @staticmethod
    def _close_response_and_socket(resp: Any, sock: Any) -> None:
        if sock is not None:
            try:
                if hasattr(sock, "shutdown"):
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                if hasattr(sock, "close"):
                    sock.close()
            except OSError:
                pass
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass

    @staticmethod
    def _is_valid_asset_file(filename: str, path: Path) -> bool:
        """Verify structural integrity of a downloaded/cached MediaPipe asset file."""
        try:
            if not path.is_file() or path.stat().st_size < 10_000:
                return False
            with path.open("rb") as fh:
                head = fh.read(8)
        except OSError:
            return False

        suffix = Path(filename).suffix.lower()
        is_tflite = len(head) >= 8 and head[4:8] == b"TFL3"
        if suffix == ".tflite":
            return is_tflite
        if suffix == ".task":
            # MediaPipe .task bundles are ZIP archives that may carry leading alignment/preamble
            # bytes (for example, official hand_landmarker.task starts with 00 00 PK\x03\x04).
            # Validate directly via ZipFile EOCD, central directory, and member CRC32 regardless
            # of leading alignment bytes; also accept raw TFL3 FlatBuffers for forward compatibility.
            if is_tflite:
                return True
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    if not zf.namelist():
                        return False
                    return zf.testzip() is None
            except (
                zipfile.BadZipFile,
                OSError,
                EOFError,
                ValueError,
                RuntimeError,
                zlib.error,
            ):
                return False
        return True

    @staticmethod
    def _parse_expected_content_length(resp: Any) -> int | None:
        headers = getattr(resp, "headers", None)
        if headers is None:
            return None
        try:
            content_encoding = str(headers.get("Content-Encoding") or "").strip().lower()
            if content_encoding and content_encoding != "identity":
                return None
            raw_cl = headers.get("Content-Length")
        except Exception:
            return None
        if raw_cl is None:
            return None
        try:
            val = int(str(raw_cl).strip())
        except (TypeError, ValueError):
            return None
        return val if val >= 0 else None

    def _ensure_model_asset(
        self,
        filename: str,
        url: str,
        *,
        cancel_check: Callable[[], None] | None = None,
        total_timeout_s: float = 30.0,
    ) -> Path | None:
        cache_dir = self._cache_dir(create=False)
        target = cache_dir / filename
        if target.is_file():
            if self._is_valid_asset_file(filename, target):
                return target
            # Evict corrupt/truncated cached file so recovery download can replace it cleanly.
            LOGGER.info("Removing corrupt cached MediaPipe hand-guard asset: %s", filename)
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        if not self.allow_download:
            return None
        retry_after = self._asset_retry_after.get(filename, 0.0)
        if time.monotonic() < retry_after:
            return None
        self._check_cancel(cancel_check)
        cache_dir = self._cache_dir(create=True)
        tmp_path = cache_dir / f".{filename}.tmp.{os.getpid()}.{threading.get_ident()}"
        deadline = time.monotonic() + max(1.0, float(total_timeout_s))

        # Run the blocking HTTP open + streaming read inside a dedicated daemon worker with a
        # generous per-socket timeout (up to 15s) so normal 0.5-10s network pauses never poison
        # CPython's SocketIO._timeout_occurred state, while the caller polls cancel_check() and
        # the overall deadline every 0.15s and immediately shuts down the socket on cancellation.
        state_lock = threading.Lock()
        active_handles: dict[str, Any] = {"resp": None, "sock": None}
        cancel_event = threading.Event()
        done_event = threading.Event()
        result: dict[str, Any] = {"ok": False, "err": None}

        def _abort_active() -> None:
            cancel_event.set()
            with state_lock:
                r = active_handles["resp"]
                s = active_handles["sock"]
                active_handles["resp"] = None
                active_handles["sock"] = None
            # Prefer non-blocking socket interruption so the caller thread never blocks on
            # BufferedReader's C mutex while the worker thread is still inside read1().
            if s is not None:
                self._interrupt_socket(s)
            elif r is not None:
                self._close_response_and_socket(r, None)

        def _download_worker() -> None:
            req = urllib.request.Request(url, headers={"User-Agent": "ColabOne/1.0"})
            try:
                for attempt in range(2):
                    if cancel_event.is_set():
                        return
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.25:
                        result["err"] = TimeoutError(f"download timed out after {total_timeout_s:.0f}s: {filename}")
                        return
                    per_req_timeout = max(1.0, min(15.0, remaining))
                    opened: Any = None
                    sock: Any = None
                    try:
                        opened = urllib.request.urlopen(req, timeout=per_req_timeout)
                        sock = self._extract_response_socket(opened)
                        with state_lock:
                            if cancel_event.is_set():
                                self._close_response_and_socket(opened, sock)
                                return
                            active_handles["resp"] = opened
                            active_handles["sock"] = sock

                        expected_bytes = self._parse_expected_content_length(opened)
                        read_fn = getattr(opened, "read1", opened.read)
                        total_bytes = 0
                        with tmp_path.open("wb") as fh:
                            while not cancel_event.is_set():
                                if time.monotonic() >= deadline:
                                    raise TimeoutError(
                                        f"download timed out after {total_timeout_s:.0f}s: {filename}"
                                    )
                                chunk = read_fn(16_384)
                                if not chunk:
                                    break
                                fh.write(chunk)
                                total_bytes += len(chunk)

                        if cancel_event.is_set():
                            return
                        if expected_bytes is not None and total_bytes != expected_bytes:
                            raise OSError(
                                f"truncated download for {filename}: received {total_bytes}/{expected_bytes} bytes"
                            )
                        if not self._is_valid_asset_file(filename, tmp_path):
                            raise ValueError(
                                f"corrupt or incomplete MediaPipe asset ({total_bytes} bytes): {filename}"
                            )
                        os.replace(tmp_path, target)
                        result["ok"] = True
                        return
                    except Exception as exc:
                        result["err"] = exc
                        # Always discard a timed-out/failed HTTPResponse and open a fresh request
                        # on retry (never resume reading a timed-out CPython SocketIO object).
                        with state_lock:
                            active_handles["resp"] = None
                            active_handles["sock"] = None
                        self._close_response_and_socket(opened, sock)
                        try:
                            tmp_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                        if cancel_event.is_set():
                            return
                        if attempt == 0 and (deadline - time.monotonic()) > 4.0:
                            if cancel_event.wait(timeout=0.25):
                                return
                            continue
                        return
                    finally:
                        with state_lock:
                            active_handles["resp"] = None
                            active_handles["sock"] = None
                        self._close_response_and_socket(opened, sock)
            finally:
                if not result["ok"]:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                done_event.set()

        worker = threading.Thread(target=_download_worker, daemon=True)
        worker.start()
        try:
            while not done_event.wait(timeout=0.15):
                self._check_cancel(cancel_check)
                if time.monotonic() >= deadline:
                    _abort_active()
                    worker.join(timeout=1.0)
                    self._asset_retry_after[filename] = (
                        time.monotonic() + COLABONE_HAND_ASSET_RETRY_COOLDOWN_S
                    )
                    LOGGER.info(
                        "Failed to download MediaPipe hand-guard asset %s: timed out after %.0fs",
                        filename,
                        total_timeout_s,
                    )
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    return None

            self._check_cancel(cancel_check)
            if result["ok"] and target.is_file():
                self._asset_retry_after.pop(filename, None)
                return target
            self._asset_retry_after[filename] = (
                time.monotonic() + COLABONE_HAND_ASSET_RETRY_COOLDOWN_S
            )
            LOGGER.info(
                "Failed to download MediaPipe hand-guard asset %s: %s",
                filename,
                result.get("err") or "incomplete download",
            )
            return None
        except ColabOneCancelledError:
            _abort_active()
            worker.join(timeout=1.0)
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def _load_mediapipe(
        self, *, cancel_check: Callable[[], None] | None = None
    ) -> Any:
        self._check_cancel(cancel_check)
        with self._lock:
            self._check_cancel(cancel_check)
            if self._mp_checked:
                return self._mp_module
            try:
                import mediapipe as mp  # type: ignore[import-not-found]

                self._mp_module = mp
                self._mp_checked = True
                return mp
            except Exception:
                pass

            if self.allow_auto_pip and not self._pip_attempted:
                self._check_cancel(cancel_check)
                proc: subprocess.Popen[Any] | None = None
                try:
                    popen_kwargs: dict[str, Any] = {
                        "stdin": subprocess.DEVNULL,
                        "stdout": subprocess.DEVNULL,
                        "stderr": subprocess.DEVNULL,
                    }
                    if os.name != "nt":
                        popen_kwargs["start_new_session"] = True
                    proc = subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "pip",
                            "install",
                            "--quiet",
                            "--no-input",
                            "--upgrade-strategy",
                            "only-if-needed",
                            "mediapipe",
                        ],
                        **popen_kwargs,
                    )
                    deadline = time.monotonic() + 90.0
                    while proc.poll() is None:
                        self._check_cancel(cancel_check)
                        if time.monotonic() >= deadline:
                            self._terminate_subprocess(proc)
                            raise TimeoutError("mediapipe pip install timed out after 90s")
                        try:
                            proc.wait(timeout=0.2)
                        except subprocess.TimeoutExpired:
                            continue
                    self._check_cancel(cancel_check)
                    self._pip_attempted = True
                    importlib.invalidate_caches()
                    import mediapipe as mp  # type: ignore[import-not-found]

                    self._mp_module = mp
                    self._mp_checked = True
                    return mp
                except ColabOneCancelledError:
                    if proc is not None:
                        self._terminate_subprocess(proc)
                    raise
                except Exception as exc:
                    if proc is not None:
                        self._terminate_subprocess(proc)
                    self._pip_attempted = True
                    LOGGER.info("Optional mediapipe auto-install skipped: %s", exc)
            self._mp_checked = True
            return None

    def _detect_tasks_face_landmarker(
        self, mp: Any, rgb_array: Any, det_w: int, det_h: int
    ) -> ColabOneFaceDetection | None:
        """Measure exact forehead-to-chin facial height via 468-pt FaceLandmarker (immune to hair/tiaras)."""
        if self._tasks_face_landmarker is None:
            return None

        def _best_lm_face_in(arr: Any, w: int, h: int, off_x: int = 0, off_y: int = 0) -> ColabOneFaceDetection | None:
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=arr)
            fres = self._tasks_face_landmarker.detect(mp_img)
            best_det: ColabOneFaceDetection | None = None
            best_area = 0.0
            for lms in getattr(fres, "face_landmarks", None) or []:
                if len(lms) < 460:
                    continue
                xs = [float(lm.x) * w for lm in lms if math.isfinite(float(lm.x))]
                ys = [float(lm.y) * h for lm in lms if math.isfinite(float(lm.y))]
                if not xs or not ys:
                    continue
                # Landmark #10 = upper forehead boundary, #152 = menton (chin bottom),
                # #234 / #454 = left/right zygomatic cheek edges. Strictly excludes hair buns & tiaras.
                y_top = float(lms[10].y) * h
                y_bot = float(lms[152].y) * h
                if not (math.isfinite(y_top) and math.isfinite(y_bot) and y_bot > y_top + 8.0):
                    y_top, y_bot = min(ys), max(ys)
                x_left = min(xs)
                x_right = max(xs)
                fx0 = max(0.0, x_left) + off_x
                fy0 = max(0.0, y_top) + off_y
                fx1 = min(float(w), x_right) + off_x
                fy1 = min(float(h), y_bot) + off_y
                area = max(0.0, fx1 - fx0) * max(0.0, fy1 - fy0)
                if area > best_area:
                    best_area = area
                    best_det = ColabOneFaceDetection(
                        bbox=(fx0, fy0, fx1, fy1),
                        score=1.0,
                        source="face_landmarker",
                    )
            return best_det

        try:
            face = _best_lm_face_in(rgb_array, det_w, det_h)
            if face is not None:
                return face
            import numpy as np  # type: ignore[import-not-found]

            upper_h = min(det_h, max(64, int(round(det_h * 0.55))))
            upper_arr = np.ascontiguousarray(rgb_array[:upper_h, :, :])
            return _best_lm_face_in(upper_arr, det_w, int(upper_arr.shape[0]), off_x=0, off_y=0)
        except Exception as exc:
            LOGGER.info("MediaPipe Tasks FaceLandmarker detection failed: %s", exc)
            return None

    def _detect_tasks_face(
        self, mp: Any, rgb_array: Any, det_w: int, det_h: int
    ) -> ColabOneFaceDetection | None:
        # Prefer 468-point FaceLandmarker first so tiaras, headbands, and hair buns can never
        # inflate the face height denominator; fall back cleanly to BlazeFace if missed.
        lm_face = self._detect_tasks_face_landmarker(mp, rgb_array, det_w, det_h)
        if lm_face is not None:
            return lm_face
        if self._tasks_face_detector is None:
            return None

        def _best_face_in(arr: Any, w: int, h: int, off_x: int = 0, off_y: int = 0) -> ColabOneFaceDetection | None:
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=arr)
            fres = self._tasks_face_detector.detect(mp_img)
            best_det: ColabOneFaceDetection | None = None
            best_area = 0.0
            for det in getattr(fres, "detections", None) or []:
                bb = getattr(det, "bounding_box", None)
                if bb is None:
                    continue
                fx0 = float(max(0, bb.origin_x)) + off_x
                fy0 = float(max(0, bb.origin_y)) + off_y
                fx1 = float(min(w, bb.origin_x + bb.width)) + off_x
                fy1 = float(min(h, bb.origin_y + bb.height)) + off_y
                area = max(0.0, fx1 - fx0) * max(0.0, fy1 - fy0)
                if area > best_area:
                    best_area = area
                    cats = getattr(det, "categories", None) or []
                    score = float(cats[0].score) if cats else 1.0
                    best_det = ColabOneFaceDetection(bbox=(fx0, fy0, fx1, fy1), score=score, source="detector")
            return best_det

        try:
            face = _best_face_in(rgb_array, det_w, det_h)
            if face is not None:
                return face
            # Full-body lookbook shots often render a child's face at ~8-11% of image height,
            # which short-range BlazeFace can miss on the full canvas; retry on the top 55% crop.
            import numpy as np  # type: ignore[import-not-found]

            upper_h = min(det_h, max(64, int(round(det_h * 0.55))))
            upper_arr = np.ascontiguousarray(rgb_array[:upper_h, :, :])
            return _best_face_in(upper_arr, det_w, int(upper_arr.shape[0]), off_x=0, off_y=0)
        except Exception as exc:
            LOGGER.info("MediaPipe Tasks face detection failed: %s", exc)
            return None

    def _inspect_with_tasks(
        self,
        mp: Any,
        rgb_array: Any,
        det_w: int,
        det_h: int,
        scale_x: float,
        scale_y: float,
        *,
        cancel_check: Callable[[], None] | None = None,
    ) -> tuple[ColabOneFaceDetection | None, list[ColabOneHandDetection]] | None:
        self._check_cancel(cancel_check)
        with self._lock:
            self._check_cancel(cancel_check)
            if self._tasks_failed:
                return None
            try:
                from mediapipe.tasks import python as mp_python  # type: ignore[import-not-found]
                from mediapipe.tasks.python import vision as mp_vision  # type: ignore[import-not-found]
            except Exception:
                self._tasks_failed = True
                return None

            if self._tasks_hand_landmarker is None:
                hand_model = self._ensure_model_asset(
                    "hand_landmarker.task",
                    COLABONE_HAND_LANDMARKER_URL,
                    cancel_check=cancel_check,
                )
                if hand_model is None:
                    # Do NOT permanently set _tasks_failed on a transient network failure (or
                    # offline allow_download=False); _ensure_model_asset applies a bounded retry
                    # cooldown so future tasks automatically recover once connectivity returns.
                    return None
                try:
                    hand_opts = mp_vision.HandLandmarkerOptions(
                        base_options=mp_python.BaseOptions(model_asset_path=str(hand_model)),
                        num_hands=4,
                        min_hand_detection_confidence=0.35,
                        min_hand_presence_confidence=0.35,
                    )
                    self._tasks_hand_landmarker = mp_vision.HandLandmarker.create_from_options(hand_opts)
                except Exception as exc:
                    LOGGER.info("MediaPipe Tasks HandLandmarker init failed: %s", exc)
                    if self.allow_download and "hand_landmarker.task" not in self._asset_repaired:
                        # Quarantine/delete suspect cached file and retry download once before
                        # concluding MediaPipe Tasks itself is incompatible.
                        self._asset_repaired.add("hand_landmarker.task")
                        self._asset_retry_after.pop("hand_landmarker.task", None)
                        try:
                            hand_model.unlink(missing_ok=True)
                        except OSError:
                            pass
                        fresh_hand = self._ensure_model_asset(
                            "hand_landmarker.task",
                            COLABONE_HAND_LANDMARKER_URL,
                            cancel_check=cancel_check,
                        )
                        if fresh_hand is None:
                            return None
                        try:
                            hand_opts = mp_vision.HandLandmarkerOptions(
                                base_options=mp_python.BaseOptions(model_asset_path=str(fresh_hand)),
                                num_hands=4,
                                min_hand_detection_confidence=0.35,
                                min_hand_presence_confidence=0.35,
                            )
                            self._tasks_hand_landmarker = (
                                mp_vision.HandLandmarker.create_from_options(hand_opts)
                            )
                        except Exception as retry_exc:
                            LOGGER.info(
                                "MediaPipe Tasks HandLandmarker init failed after re-download: %s",
                                retry_exc,
                            )
                            self._tasks_failed = True
                            return None
                    else:
                        self._tasks_failed = True
                        return None

            if self._tasks_face_landmarker is None and hasattr(mp_vision, "FaceLandmarker"):
                flm_model = self._ensure_model_asset(
                    "face_landmarker.task",
                    COLABONE_FACE_LANDMARKER_URL,
                    cancel_check=cancel_check,
                )
                if flm_model is not None:
                    try:
                        flm_opts = mp_vision.FaceLandmarkerOptions(
                            base_options=mp_python.BaseOptions(model_asset_path=str(flm_model)),
                            num_faces=1,
                            min_face_detection_confidence=0.35,
                            min_face_presence_confidence=0.35,
                        )
                        self._tasks_face_landmarker = mp_vision.FaceLandmarker.create_from_options(flm_opts)
                    except Exception as exc:
                        LOGGER.info("MediaPipe Tasks FaceLandmarker init failed: %s", exc)
                        if (
                            self.allow_download
                            and "face_landmarker.task" not in self._asset_repaired
                        ):
                            self._asset_repaired.add("face_landmarker.task")
                            self._asset_retry_after.pop("face_landmarker.task", None)
                            try:
                                flm_model.unlink(missing_ok=True)
                            except OSError:
                                pass
                            fresh_flm = self._ensure_model_asset(
                                "face_landmarker.task",
                                COLABONE_FACE_LANDMARKER_URL,
                                cancel_check=cancel_check,
                            )
                            if fresh_flm is not None:
                                try:
                                    flm_opts = mp_vision.FaceLandmarkerOptions(
                                        base_options=mp_python.BaseOptions(
                                            model_asset_path=str(fresh_flm)
                                        ),
                                        num_faces=1,
                                        min_face_detection_confidence=0.35,
                                        min_face_presence_confidence=0.35,
                                    )
                                    self._tasks_face_landmarker = (
                                        mp_vision.FaceLandmarker.create_from_options(flm_opts)
                                    )
                                except Exception as retry_exc:
                                    LOGGER.info(
                                        "MediaPipe Tasks FaceLandmarker init failed after re-download: %s",
                                        retry_exc,
                                    )

            if self._tasks_face_detector is None:
                face_model = self._ensure_model_asset(
                    "blaze_face_short_range.tflite",
                    COLABONE_FACE_DETECTOR_URL,
                    cancel_check=cancel_check,
                )
                if face_model is not None:
                    try:
                        face_opts = mp_vision.FaceDetectorOptions(
                            base_options=mp_python.BaseOptions(model_asset_path=str(face_model)),
                            min_detection_confidence=0.35,
                        )
                        self._tasks_face_detector = mp_vision.FaceDetector.create_from_options(face_opts)
                    except Exception as exc:
                        LOGGER.info("MediaPipe Tasks FaceDetector init failed: %s", exc)
                        if (
                            self.allow_download
                            and "blaze_face_short_range.tflite" not in self._asset_repaired
                        ):
                            self._asset_repaired.add("blaze_face_short_range.tflite")
                            self._asset_retry_after.pop("blaze_face_short_range.tflite", None)
                            try:
                                face_model.unlink(missing_ok=True)
                            except OSError:
                                pass
                            fresh_face = self._ensure_model_asset(
                                "blaze_face_short_range.tflite",
                                COLABONE_FACE_DETECTOR_URL,
                                cancel_check=cancel_check,
                            )
                            if fresh_face is not None:
                                try:
                                    face_opts = mp_vision.FaceDetectorOptions(
                                        base_options=mp_python.BaseOptions(
                                            model_asset_path=str(fresh_face)
                                        ),
                                        min_detection_confidence=0.35,
                                    )
                                    self._tasks_face_detector = (
                                        mp_vision.FaceDetector.create_from_options(face_opts)
                                    )
                                except Exception as retry_exc:
                                    LOGGER.info(
                                        "MediaPipe Tasks FaceDetector init failed after re-download: %s",
                                        retry_exc,
                                    )

            self._check_cancel(cancel_check)
            # Hold self._lock across C++ MediaPipe Tasks detect() calls so concurrent task
            # cancellation/restart never races on the same native HandLandmarker / FaceDetector.
            face_small = self._detect_tasks_face(mp, rgb_array, det_w, det_h)
            self._check_cancel(cancel_check)
            try:
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_array)
                hres = self._tasks_hand_landmarker.detect(mp_image)
            except Exception as exc:
                LOGGER.info("MediaPipe Tasks hand detection failed: %s", exc)
                return None

        face_det: ColabOneFaceDetection | None = None
        if face_small is not None:
            fx0, fy0, fx1, fy1 = face_small.bbox
            face_det = ColabOneFaceDetection(
                bbox=(fx0 * scale_x, fy0 * scale_y, fx1 * scale_x, fy1 * scale_y),
                score=face_small.score,
                source=getattr(face_small, "source", "detector"),
            )

        hands_out: list[ColabOneHandDetection] = []

        full_w = det_w * scale_x
        full_h = det_h * scale_y
        hand_lms = getattr(hres, "hand_landmarks", None) or []
        handedness_list = getattr(hres, "handedness", None) or []
        for idx, lms in enumerate(hand_lms):
            pts = [(float(lm.x) * full_w, float(lm.y) * full_h) for lm in lms]
            h_label = ""
            h_score = 1.0
            if idx < len(handedness_list) and handedness_list[idx]:
                cat = handedness_list[idx][0]
                h_label = str(getattr(cat, "category_name", "") or "").strip().lower()
                h_score = float(getattr(cat, "score", 1.0) or 1.0)
            hands_out.append(
                build_colabone_hand_detection_from_landmarks(
                    pts, handedness=h_label, score=h_score
                )
            )
        return face_det, hands_out

    def _inspect_with_solutions(
        self, mp: Any, rgb_array: Any, det_w: int, det_h: int, scale_x: float, scale_y: float
    ) -> tuple[ColabOneFaceDetection | None, list[ColabOneHandDetection]] | None:
        solutions = getattr(mp, "solutions", None)
        if solutions is None:
            return None
        full_w = det_w * scale_x
        full_h = det_h * scale_y
        face_det: ColabOneFaceDetection | None = None
        try:
            import numpy as np  # type: ignore[import-not-found]

            def _scan_face(fd: Any, arr: Any, w: int, h: int) -> ColabOneFaceDetection | None:
                fres = fd.process(arr)
                best_det: ColabOneFaceDetection | None = None
                best_area = 0.0
                for det in getattr(fres, "detections", None) or []:
                    rbb = det.location_data.relative_bounding_box
                    fx0 = max(0.0, float(rbb.xmin) * w)
                    fy0 = max(0.0, float(rbb.ymin) * h)
                    fx1 = min(float(w), (float(rbb.xmin) + float(rbb.width)) * w)
                    fy1 = min(float(h), (float(rbb.ymin) + float(rbb.height)) * h)
                    area = max(0.0, fx1 - fx0) * max(0.0, fy1 - fy0)
                    if area > best_area:
                        best_area = area
                        scores = getattr(det, "score", None) or [1.0]
                        best_det = ColabOneFaceDetection(
                            bbox=(fx0 * scale_x, fy0 * scale_y, fx1 * scale_x, fy1 * scale_y),
                            score=float(scores[0]),
                        )
                return best_det

            with solutions.face_detection.FaceDetection(
                model_selection=1, min_detection_confidence=0.35
            ) as fd:
                face_det = _scan_face(fd, rgb_array, det_w, det_h)
                if face_det is None:
                    upper_h = min(det_h, max(64, int(round(det_h * 0.55))))
                    upper_arr = np.ascontiguousarray(rgb_array[:upper_h, :, :])
                    face_det = _scan_face(fd, upper_arr, det_w, int(upper_arr.shape[0]))
        except Exception as exc:
            LOGGER.info("MediaPipe solutions face detection failed: %s", exc)

        hands_out: list[ColabOneHandDetection] = []
        try:
            with solutions.hands.Hands(
                static_image_mode=True,
                max_num_hands=4,
                min_detection_confidence=0.35,
            ) as hd:
                hres = hd.process(rgb_array)
                hand_lms = getattr(hres, "multi_hand_landmarks", None) or []
                handedness_list = getattr(hres, "multi_handedness", None) or []
                for idx, lm_set in enumerate(hand_lms):
                    pts = [(float(lm.x) * full_w, float(lm.y) * full_h) for lm in lm_set.landmark]
                    h_label = ""
                    h_score = 1.0
                    if idx < len(handedness_list) and handedness_list[idx].classification:
                        cls = handedness_list[idx].classification[0]
                        h_label = str(getattr(cls, "label", "") or "").strip().lower()
                        h_score = float(getattr(cls, "score", 1.0) or 1.0)
                    hands_out.append(
                        build_colabone_hand_detection_from_landmarks(
                            pts, handedness=h_label, score=h_score
                        )
                    )
        except Exception as exc:
            LOGGER.info("MediaPipe solutions hand detection failed: %s", exc)
            return None
        return face_det, hands_out

    def inspect_image(
        self,
        image_path: Path,
        *,
        cancel_check: Callable[[], None] | None = None,
    ) -> tuple[ColabOneFaceDetection | None, list[ColabOneHandDetection], str, tuple[int, int]]:
        self._check_cancel(cancel_check)
        if self._detector_fn is None and self._load_mediapipe(cancel_check=cancel_check) is None:
            return None, [], "unavailable", (0, 0)

        from PIL import Image, ImageOps

        self._check_cancel(cancel_check)
        with Image.open(image_path) as raw_im:
            raw_im.load()
            rgb_im = ImageOps.exif_transpose(raw_im).convert("RGB")
        img_w, img_h = rgb_im.size

        if self._detector_fn is not None:
            self._check_cancel(cancel_check)
            face_det, hands, backend = self._detector_fn(image_path)
            return face_det, list(hands), str(backend or "custom"), (img_w, img_h)

        mp = self._load_mediapipe(cancel_check=cancel_check)
        if mp is None:
            return None, [], "unavailable", (img_w, img_h)

        # Downscale oversized 2K/3K frames to max side 1280 for faster, more stable CPU detection
        # and scale all returned face/hand coordinates back into full-resolution pixel space.
        max_side = max(img_w, img_h)
        if max_side > 1280:
            ratio = 1280.0 / float(max_side)
            det_w = max(64, int(round(img_w * ratio)))
            det_h = max(64, int(round(img_h * ratio)))
            det_im = rgb_im.resize((det_w, det_h), Image.Resampling.BILINEAR)
        else:
            det_w, det_h = img_w, img_h
            det_im = rgb_im
        scale_x = float(img_w) / float(det_w)
        scale_y = float(img_h) / float(det_h)

        try:
            import numpy as np  # type: ignore[import-not-found]

            rgb_array = np.ascontiguousarray(np.asarray(det_im, dtype=np.uint8))
        except Exception:
            return None, [], "unavailable", (img_w, img_h)

        tasks_res = self._inspect_with_tasks(
            mp, rgb_array, det_w, det_h, scale_x, scale_y, cancel_check=cancel_check
        )
        if tasks_res is not None:
            return tasks_res[0], tasks_res[1], "mediapipe_tasks", (img_w, img_h)

        self._check_cancel(cancel_check)
        sol_res = self._inspect_with_solutions(mp, rgb_array, det_w, det_h, scale_x, scale_y)
        if sol_res is not None:
            return sol_res[0], sol_res[1], "mediapipe_solutions", (img_w, img_h)

        return None, [], "unavailable", (img_w, img_h)

    @staticmethod
    def _extract_pose_visibility(lm: Any) -> float:
        vis_raw = getattr(lm, "visibility", None)
        if vis_raw is None:
            vis_raw = getattr(lm, "presence", None)
        if vis_raw is None:
            return 1.0
        try:
            val = float(vis_raw)
        except (TypeError, ValueError):
            return 0.0
        return val if math.isfinite(val) else 0.0

    def _detect_pose_with_tasks(
        self,
        mp: Any,
        rgb_array: Any,
        det_w: int,
        det_h: int,
        scale_x: float,
        scale_y: float,
        *,
        cancel_check: Callable[[], None] | None = None,
    ) -> list[tuple[float, float, float]] | None:
        self._check_cancel(cancel_check)
        with self._lock:
            self._check_cancel(cancel_check)
            if self._tasks_pose_failed:
                return None
            try:
                from mediapipe.tasks import python as mp_python  # type: ignore[import-not-found]
                from mediapipe.tasks.python import vision as mp_vision  # type: ignore[import-not-found]
            except Exception:
                self._tasks_pose_failed = True
                return None

            if self._tasks_pose_landmarker is None:
                pose_model = self._ensure_model_asset(
                    "pose_landmarker_lite.task",
                    COLABONE_POSE_LANDMARKER_URL,
                    cancel_check=cancel_check,
                )
                if pose_model is None:
                    return None
                try:
                    pose_opts = mp_vision.PoseLandmarkerOptions(
                        base_options=mp_python.BaseOptions(model_asset_path=str(pose_model)),
                        num_poses=1,
                        min_pose_detection_confidence=0.4,
                        min_pose_presence_confidence=0.4,
                    )
                    self._tasks_pose_landmarker = mp_vision.PoseLandmarker.create_from_options(pose_opts)
                except Exception as exc:
                    LOGGER.info("MediaPipe Tasks PoseLandmarker init failed: %s", exc)
                    if self.allow_download and "pose_landmarker_lite.task" not in self._asset_repaired:
                        self._asset_repaired.add("pose_landmarker_lite.task")
                        self._asset_retry_after.pop("pose_landmarker_lite.task", None)
                        try:
                            pose_model.unlink(missing_ok=True)
                        except OSError:
                            pass
                        fresh_pose = self._ensure_model_asset(
                            "pose_landmarker_lite.task",
                            COLABONE_POSE_LANDMARKER_URL,
                            cancel_check=cancel_check,
                        )
                        if fresh_pose is None:
                            return None
                        try:
                            pose_opts = mp_vision.PoseLandmarkerOptions(
                                base_options=mp_python.BaseOptions(model_asset_path=str(fresh_pose)),
                                num_poses=1,
                                min_pose_detection_confidence=0.4,
                                min_pose_presence_confidence=0.4,
                            )
                            self._tasks_pose_landmarker = (
                                mp_vision.PoseLandmarker.create_from_options(pose_opts)
                            )
                        except Exception as retry_exc:
                            LOGGER.info(
                                "MediaPipe Tasks PoseLandmarker init failed after re-download: %s",
                                retry_exc,
                            )
                            self._tasks_pose_failed = True
                            return None
                    else:
                        self._tasks_pose_failed = True
                        return None

            self._check_cancel(cancel_check)
            try:
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_array)
                pres = self._tasks_pose_landmarker.detect(mp_image)
            except Exception as exc:
                LOGGER.info("MediaPipe Tasks pose detection failed: %s", exc)
                return None

        full_w = det_w * scale_x
        full_h = det_h * scale_y
        poses = getattr(pres, "pose_landmarks", None) or []
        if not poses:
            return []
        return [
            (
                float(lm.x) * full_w,
                float(lm.y) * full_h,
                self._extract_pose_visibility(lm),
            )
            for lm in poses[0]
        ]

    def _detect_pose_with_solutions(
        self, mp: Any, rgb_array: Any, det_w: int, det_h: int, scale_x: float, scale_y: float
    ) -> list[tuple[float, float, float]] | None:
        solutions = getattr(mp, "solutions", None)
        if solutions is None or not hasattr(solutions, "pose"):
            return None
        full_w = det_w * scale_x
        full_h = det_h * scale_y
        try:
            with solutions.pose.Pose(
                static_image_mode=True,
                model_complexity=0,
                min_detection_confidence=0.4,
            ) as pd:
                pres = pd.process(rgb_array)
                lm_set = getattr(pres, "pose_landmarks", None)
                if lm_set is None or not getattr(lm_set, "landmark", None):
                    return []
                return [
                    (
                        float(lm.x) * full_w,
                        float(lm.y) * full_h,
                        self._extract_pose_visibility(lm),
                    )
                    for lm in lm_set.landmark
                ]
        except Exception as exc:
            LOGGER.info("MediaPipe solutions pose detection failed: %s", exc)
            return None

    def detect_pose_landmarks(
        self,
        image_path: Path,
        *,
        cancel_check: Callable[[], None] | None = None,
    ) -> tuple[list[tuple[float, float, float]], str]:
        self._check_cancel(cancel_check)
        if self._pose_detector_fn is not None:
            lms, backend = self._pose_detector_fn(image_path)
            return list(lms or []), str(backend or "custom_pose")
        if self._detector_fn is not None:
            return [], "unavailable"

        mp = self._load_mediapipe(cancel_check=cancel_check)
        if mp is None:
            return [], "unavailable"

        from PIL import Image, ImageOps

        self._check_cancel(cancel_check)
        with Image.open(image_path) as raw_im:
            raw_im.load()
            rgb_im = ImageOps.exif_transpose(raw_im).convert("RGB")
        img_w, img_h = rgb_im.size
        max_side = max(img_w, img_h)
        if max_side > 1280:
            ratio = 1280.0 / float(max_side)
            det_w = max(64, int(round(img_w * ratio)))
            det_h = max(64, int(round(img_h * ratio)))
            det_im = rgb_im.resize((det_w, det_h), Image.Resampling.BILINEAR)
        else:
            det_w, det_h = img_w, img_h
            det_im = rgb_im
        scale_x = float(img_w) / float(det_w)
        scale_y = float(img_h) / float(det_h)

        try:
            import numpy as np  # type: ignore[import-not-found]

            rgb_array = np.ascontiguousarray(np.asarray(det_im, dtype=np.uint8))
        except Exception:
            return [], "unavailable"

        tasks_lms = self._detect_pose_with_tasks(
            mp, rgb_array, det_w, det_h, scale_x, scale_y, cancel_check=cancel_check
        )
        if tasks_lms is not None:
            return tasks_lms, "mediapipe_tasks_pose"

        self._check_cancel(cancel_check)
        sol_lms = self._detect_pose_with_solutions(mp, rgb_array, det_w, det_h, scale_x, scale_y)
        if sol_lms is not None:
            return sol_lms, "mediapipe_solutions_pose"

        return [], "unavailable"

    def infer_model_reference_profile(
        self,
        model_paths: list[Path],
        *,
        cancel_check: Callable[[], None] | None = None,
    ) -> ColabOneModelReferenceProfile:
        """Estimate child-vs-adult anthropometric tier and baseline hand-to-face ratio from model photos."""
        self._check_cancel(cancel_check)
        if not model_paths:
            return ColabOneModelReferenceProfile()

        def _median(vals: list[float]) -> float | None:
            if not vals:
                return None
            ordered = sorted(vals)
            mid = len(ordered) // 2
            if len(ordered) % 2 == 1:
                return ordered[mid]
            return (ordered[mid - 1] + ordered[mid]) * 0.5

        heads_samples: list[float] = []
        torso_samples: list[float] = []
        shoulder_samples: list[float] = []
        wrist_drop_samples: list[float] = []
        h2f_samples: list[float] = []
        a2f_samples: list[float] = []
        last_backend = "unavailable"

        for raw_path in model_paths[:2]:
            self._check_cancel(cancel_check)
            path = Path(raw_path)
            if not path.is_file():
                continue
            try:
                face, hands, backend, (img_w, img_h) = self.inspect_image(
                    path, cancel_check=cancel_check
                )
            except ColabOneCancelledError:
                raise
            except Exception:
                continue
            if backend != "unavailable":
                last_backend = backend
            if face is None or face.height < 12.0 or face.width < 12.0 or img_h < 64:
                continue

            fx0, fy0, fx1, fy1 = face.bbox
            face_cy = (fy0 + fy1) * 0.5
            for hand in hands:
                eff_len = hand.hand_len if hand.hand_len > 0 else max(hand.width, hand.height)
                if eff_len < 16.0:
                    continue
                h2f = eff_len / face.height
                if 0.48 <= h2f <= 1.30:
                    h2f_samples.append(h2f)
                if face.area >= 64.0:
                    a2f = hand.effective_area / face.area
                    if 0.10 <= a2f <= 1.25:
                        a2f_samples.append(a2f)
                # Hanging downward hand check for zero-pose fallback calibration.
                if len(hand.landmarks) >= 21:
                    wy = hand.landmarks[0][1]
                    tip_y = hand.landmarks[12][1]
                    if wy > fy1 + face.height * 1.35 and tip_y > wy + eff_len * 0.35:
                        wdrop = (wy - face_cy) / face.height
                        if 1.6 <= wdrop <= 6.5:
                            wrist_drop_samples.append(wdrop)

            try:
                pose_lms, pose_backend = self.detect_pose_landmarks(
                    path, cancel_check=cancel_check
                )
            except ColabOneCancelledError:
                raise
            except Exception:
                pose_lms, pose_backend = [], "unavailable"
            if pose_backend != "unavailable" and last_backend == "unavailable":
                last_backend = pose_backend

            if len(pose_lms) >= 31:
                def _pose_pt_in_frame(
                    pt: tuple[float, float, float],
                    min_vis: float,
                    *,
                    max_y_frac: float = 0.99,
                ) -> bool:
                    px, py, pv = pt
                    return (
                        math.isfinite(px)
                        and math.isfinite(py)
                        and math.isfinite(pv)
                        and pv >= min_vis
                        and 0.0 <= px <= float(img_w)
                        and 0.0 < py < float(img_h) * max_y_frac
                    )

                # Signal A: Full-body crown-to-ankle stature in full-head units (upright standing only:
                # require in-frame hips -> knees -> ankles extending downward so seated/crouching adults
                # never appear short and trigger false pediatric classification).
                ankle_ys = [
                    pose_lms[idx][1]
                    for idx in (27, 28, 29, 30)
                    if _pose_pt_in_frame(pose_lms[idx], 0.50, max_y_frac=0.985)
                    and pose_lms[idx][1] > fy1 + face.height * 2.2
                ]
                l_hip, r_hip = pose_lms[23], pose_lms[24]
                l_knee, r_knee = pose_lms[25], pose_lms[26]
                legs_extended_upright = False
                if (
                    len(ankle_ys) >= 2
                    and _pose_pt_in_frame(l_hip, 0.45)
                    and _pose_pt_in_frame(r_hip, 0.45)
                    and _pose_pt_in_frame(l_knee, 0.45)
                    and _pose_pt_in_frame(r_knee, 0.45)
                ):
                    mid_hip_y = (l_hip[1] + r_hip[1]) * 0.5
                    mid_knee_y = (l_knee[1] + r_knee[1]) * 0.5
                    ankle_y = max(ankle_ys)
                    if (
                        (mid_knee_y - mid_hip_y) >= face.height * 0.85
                        and (ankle_y - mid_knee_y) >= face.height * 0.85
                    ):
                        legs_extended_upright = True
                if legs_extended_upright:
                    ankle_y = max(ankle_ys)
                    crown_y = max(0.0, fy0 - face.height * 0.35)
                    full_head_h = max(face.height * 1.32, fy1 - crown_y)
                    heads_tall = (ankle_y - crown_y) / full_head_h
                    if 2.8 <= heads_tall <= 10.5:
                        heads_samples.append(heads_tall)

                # Signal B: Upper-body shoulder-to-face & torso-to-face ratios (works on half-body portraits).
                # Require hips genuinely inside the visible frame (<96% height) so waist-cropped adult
                # portraits with extrapolated bottom-edge hips never yield artificially short torsos.
                l_sh, r_sh = pose_lms[11], pose_lms[12]
                if _pose_pt_in_frame(l_sh, 0.55) and _pose_pt_in_frame(r_sh, 0.55):
                    sh_dx = abs(l_sh[0] - r_sh[0])
                    if sh_dx >= face.width * 0.65:
                        sh_span = _dist2d((l_sh[0], l_sh[1]), (r_sh[0], r_sh[1]))
                        sh_ratio = sh_span / face.width
                        if 0.9 <= sh_ratio <= 4.5:
                            shoulder_samples.append(sh_ratio)
                    if (
                        _pose_pt_in_frame(l_hip, 0.50, max_y_frac=0.96)
                        and _pose_pt_in_frame(r_hip, 0.50, max_y_frac=0.96)
                    ):
                        mid_sh_y = (l_sh[1] + r_sh[1]) * 0.5
                        mid_hip_y = (l_hip[1] + r_hip[1]) * 0.5
                        if mid_hip_y > mid_sh_y + face.height * 0.8:
                            torso_ratio = (mid_hip_y - mid_sh_y) / face.height
                            if 1.2 <= torso_ratio <= 5.5:
                                torso_samples.append(torso_ratio)

        med_heads = _median(heads_samples)
        med_torso = _median(torso_samples)
        med_shoulder = _median(shoulder_samples)
        med_wdrop = _median(wrist_drop_samples)
        med_h2f = _median(h2f_samples)
        med_a2f = _median(a2f_samples)

        inferred = "auto"
        reason = ""
        if med_heads is not None:
            if med_heads < 4.65:
                inferred = "kids_toddler"
                reason = f"stature({med_heads:.2f}_heads)"
            elif med_heads < 5.75:
                inferred = "kids_young"
                reason = f"stature({med_heads:.2f}_heads)"
            elif med_heads < 6.55:
                inferred = "kids_older"
                reason = f"stature({med_heads:.2f}_heads)"
            else:
                reason = f"adult_stature({med_heads:.2f}_heads)"
        elif med_torso is not None and med_shoulder is not None:
            if med_torso < 2.20 and med_shoulder < 1.60:
                inferred = "kids_toddler"
                reason = f"upper_body(torso={med_torso:.2f},shoulder={med_shoulder:.2f})"
            elif med_torso < 2.68 and med_shoulder < 1.92:
                inferred = "kids_young"
                reason = f"upper_body(torso={med_torso:.2f},shoulder={med_shoulder:.2f})"
            elif med_torso < 2.95 and med_shoulder < 2.12:
                inferred = "kids_older"
                reason = f"upper_body(torso={med_torso:.2f},shoulder={med_shoulder:.2f})"
            else:
                reason = f"adult_upper_body(torso={med_torso:.2f},shoulder={med_shoulder:.2f})"
        elif med_wdrop is not None and med_h2f is not None and len(wrist_drop_samples) >= 2:
            if med_wdrop <= 2.65 and med_h2f <= 0.74:
                inferred = "kids_toddler"
                reason = f"hanging_hands(drop={med_wdrop:.2f},h2f={med_h2f:.2f})"
            elif med_wdrop <= 3.55 and med_h2f <= 0.80:
                inferred = "kids_young"
                reason = f"hanging_hands(drop={med_wdrop:.2f},h2f={med_h2f:.2f})"
            elif med_wdrop <= 4.05 and med_h2f <= 0.86:
                inferred = "kids_older"
                reason = f"hanging_hands(drop={med_wdrop:.2f},h2f={med_h2f:.2f})"

        return ColabOneModelReferenceProfile(
            inferred_audience=inferred,
            ref_hand_to_face=med_h2f,
            ref_area_to_face=med_a2f,
            heads_tall=med_heads,
            torso_to_face=med_torso,
            shoulder_to_face=med_shoulder,
            wrist_drop_to_face=med_wdrop,
            detector_backend=last_backend,
            reason=reason,
        )


def _issue_severity_by_hand_index(audit: ColabOneHandAuditResult) -> dict[int, float]:
    """Map each hand index in audit.hands to its anatomical anomaly severity (0.0 if unflagged)."""
    out: dict[int, float] = {idx: 0.0 for idx in range(len(audit.hands))}
    by_identity = {id(h): idx for idx, h in enumerate(audit.hands)}
    for issue in audit.flagged:
        idx = by_identity.get(id(issue.hand))
        if idx is None:
            for cand_idx, cand in enumerate(audit.hands):
                if cand == issue.hand:
                    idx = cand_idx
                    break
        if idx is None:
            continue
        sev = 0.0 if issue.reasons in (("always_refine",), ("pediatric_skin_polish",)) else issue.severity
        out[idx] = max(out[idx], sev)
    return out


def _match_hands_one_to_one(
    before_hands: tuple[ColabOneHandDetection, ...] | list[ColabOneHandDetection],
    after_hands: tuple[ColabOneHandDetection, ...] | list[ColabOneHandDetection],
) -> dict[int, int]:
    """Build a 1-to-1 correspondence between before_hands and after_hands by spatial proximity + handedness.

    Prevents an erased target hand from borrowing a nearby untouched hand's detection as a fake match.
    """
    candidates: list[tuple[float, float, int, int]] = []
    for bi, bh in enumerate(before_hands):
        for ai, ah in enumerate(after_hands):
            raw_dist = _dist2d(bh.center, ah.center)
            max_dist = max(bh.width, bh.height, ah.width, ah.height, 64.0) * 1.25
            if raw_dist > max_dist:
                continue
            eff_dist = raw_dist
            if bh.handedness and ah.handedness:
                if bh.handedness == ah.handedness:
                    eff_dist *= 0.85
                else:
                    eff_dist *= 1.35
            candidates.append((eff_dist, raw_dist, bi, ai))

    candidates.sort(key=lambda item: (item[0], item[1]))
    matched: dict[int, int] = {}
    used_after: set[int] = set()
    for _eff, _raw, bi, ai in candidates:
        if bi in matched or ai in used_after:
            continue
        matched[bi] = ai
        used_after.add(ai)
    return matched


def _find_hand_index(
    hands: tuple[ColabOneHandDetection, ...],
    target: ColabOneHandDetection,
) -> int | None:
    for idx, h in enumerate(hands):
        if h is target:
            return idx
    for idx, h in enumerate(hands):
        if h == target:
            return idx
    return None


def _are_hand_metrics_comparable(
    issue: ColabOneHandIssue,
    after_face: ColabOneFaceDetection | None,
    after_hand: ColabOneHandDetection,
) -> bool:
    """Verify every metric category that triggered refinement is still measurable on after_hand."""
    needs_face = any(
        r.startswith("oversized_hand_vs_face")
        or r.startswith("large_hand_area")
        or r.startswith("wide_palm_vs_face")
        for r in issue.reasons
    )
    if needs_face and (after_face is None or after_face.height < 8.0 or after_face.area < 64.0):
        return False
    needs_finger = any(r.startswith("elongated_fingers") for r in issue.reasons)
    if needs_finger:
        palm_denom = max(after_hand.palm_len, after_hand.palm_width * 0.92)
        if palm_denom < 4.0 or after_hand.middle_finger_len < 2.0:
            return False
    needs_landmarks = any(r.startswith("malformed_fingers") for r in issue.reasons)
    if needs_landmarks and len(after_hand.landmarks) < 21:
        return False
    return True


class ColabOneFashionHandGuard:
    """Orchestrates post-generation hand proportion auditing, localized MiniMax-H3 refinement, and rollback."""

    def __init__(
        self,
        comfy_manager: Any,
        *,
        models_dir: Path | None = None,
        inspector: ColabOneFashionHandInspector | None = None,
    ) -> None:
        self.comfy = comfy_manager
        if inspector is not None:
            self.inspector = inspector
        else:
            is_colab_runtime = bool(os.environ.get("COLAB_RELEASE_TAG")) or Path("/content").is_dir()
            self.inspector = ColabOneFashionHandInspector(
                models_dir=models_dir,
                allow_download=is_colab_runtime,
                allow_auto_pip=is_colab_runtime,
            )

    def _cleanup_io_inputs(self, names: list[str]) -> None:
        io_in_dir = getattr(self.comfy, "io_in_dir", None)
        if not isinstance(io_in_dir, (str, os.PathLike)):
            return
        base_raw = Path(io_in_dir)
        if base_raw.is_symlink() or not base_raw.is_dir():
            return
        try:
            base_resolved = base_raw.resolve()
        except OSError:
            return
        for name in names:
            clean = str(name or "").strip()
            if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
                continue
            cand = base_raw / clean
            try:
                if cand.is_symlink():
                    continue
                if cand.resolve().parent == base_resolved and cand.is_file():
                    cand.unlink(missing_ok=True)
            except OSError:
                continue

    def _cleanup_io_output(self, raw_items: list[dict[str, Any]] | None) -> None:
        io_out_dir = getattr(self.comfy, "io_out_dir", None)
        if not isinstance(io_out_dir, (str, os.PathLike)):
            return
        base_raw = Path(io_out_dir)
        if base_raw.is_symlink() or not base_raw.is_dir():
            return
        try:
            base_resolved = base_raw.resolve()
        except OSError:
            return
        for item in raw_items or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("type") or "output").strip().lower() != "output":
                continue
            fname = str(item.get("filename") or "").strip()
            if not fname or "/" in fname or "\\" in fname or fname in (".", ".."):
                continue
            cand = base_raw / fname
            try:
                if cand.is_symlink():
                    continue
                if cand.resolve().parent == base_resolved and cand.is_file():
                    cand.unlink(missing_ok=True)
            except OSError:
                continue

    def inspect_model_reference_profile(
        self,
        model_paths: list[Path],
        *,
        cancel_check: Callable[[], None] | None = None,
    ) -> ColabOneModelReferenceProfile:
        try:
            return self.inspector.infer_model_reference_profile(
                model_paths, cancel_check=cancel_check
            )
        except ColabOneCancelledError:
            raise
        except Exception as exc:
            LOGGER.info("Model reference profile inspection skipped: %s", exc)
            return ColabOneModelReferenceProfile()

    @staticmethod
    def _format_hand_metrics_note(issue: ColabOneHandIssue) -> str:
        parts: list[str] = []
        if issue.hand_to_face is not None:
            parts.append(f"手脸比 {issue.hand_to_face:.2f}")
        if issue.finger_to_palm is not None:
            parts.append(f"指掌比 {issue.finger_to_palm:.2f}")
        if issue.area_to_face is not None:
            parts.append(f"面积比 {issue.area_to_face:.2f}")
        return "，".join(parts)

    @staticmethod
    def _find_issue_for_hand_index(
        audit_res: ColabOneHandAuditResult, hand_idx: int
    ) -> ColabOneHandIssue | None:
        if hand_idx < 0 or hand_idx >= len(audit_res.hands):
            return None
        target_hand = audit_res.hands[hand_idx]
        for item in audit_res.flagged:
            if item.hand is target_hand or item.hand == target_hand:
                return item
        return None

    def _upload_shot_scale_ref(
        self,
        shot_path: Path,
        work_dir: Path,
        shot_id: str,
        suffix: str,
        *,
        base_img: Any = None,
        erase_hand: ColabOneHandDetection | None = None,
        face_bbox: tuple[float, float, float, float] | None = None,
    ) -> str | None:
        from PIL import Image, ImageOps

        if base_img is not None:
            im = base_img.convert("RGB").copy()
        else:
            with Image.open(shot_path) as raw_im:
                raw_im.load()
                im = ImageOps.exif_transpose(raw_im).convert("RGB")
        if erase_hand is not None:
            # Neutralize the oversized target hand in <Picture 2> as well so multi-image
            # cross-attention cannot copy the giant adult hand silhouette back into <Picture 1>,
            # while keeping the child's face, dress, lighting, and background 100% intact.
            erase_box = compute_colabone_hand_refine_crop_box(
                im.size, erase_hand.bbox, scale_factor=2.4
            )
            erased_patch = prepare_colabone_hand_refine_input_crop(
                im,
                erase_box,
                erase_hand,
                face_bbox=face_bbox,
                erase_oversized=True,
            )
            im.paste(erased_patch, (erase_box[0], erase_box[1]))
        max_side = max(im.size)
        if max_side > 1280:
            ratio = 1280.0 / float(max_side)
            im = im.resize(
                (max(64, int(round(im.size[0] * ratio))), max(64, int(round(im.size[1] * ratio)))),
                Image.Resampling.LANCZOS,
            )
        ref_local = work_dir / f"colabone_hand_shotref_{shot_id}_{suffix}.png"
        im.save(ref_local, format="PNG")
        return self.comfy._upload_input_file(ref_local.name, ref_local)

    def inspect_image_hand_audit_dict(
        self,
        image_path: Path,
        *,
        model_audience: str = "auto",
        cancel_check: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Lightweight CPU-only face + hand landmark inspection returning compact JSON audit metadata."""
        face, hands, backend, img_size = self.inspector.inspect_image(
            image_path, cancel_check=cancel_check
        )
        audit = evaluate_colabone_hand_proportions(
            face,
            hands,
            image_size=img_size,
            model_audience=model_audience,
            guard_mode="auto",
            detector_backend=backend,
        )
        return serialize_colabone_hand_audit_meta(
            face=face,
            hands=hands,
            audit=audit,
            image_size=img_size,
            model_audience=model_audience,
            detector_backend=backend,
            refiner_engine="",
            refiner_pending=False,
        )

    def maybe_refine_shot(
        self,
        *,
        task: Any,
        wf: dict[str, Any],
        shot: dict[str, Any],
        image_path: Path,
        work_dir: Path,
        filenames: dict[str, str],
        model_audience: str = "auto",
        guard_mode: str = "auto",
        refiner_engine: str = "colab_qwen_edit",
        primary_model_comfy_name: str | None = None,
        steps: int = 6,
        seed: int = 42,
        shot_label: str = "",
        progress_range: tuple[float, float] | None = None,
        ref_hand_to_face: float | None = None,
        polish_pediatric_hands: bool = False,
        before_gpu_refine: Callable[[], None] | None = None,
    ) -> ColabOneHandRefineOutcome:
        mode = resolve_colabone_hand_guard_mode(guard_mode)
        requested_engine = resolve_colabone_hand_refiner_engine(refiner_engine)
        if mode == "off":
            return ColabOneHandRefineOutcome(
                image_path=image_path,
                refined_count=0,
                rolled_back_count=0,
                detector_backend="disabled",
                initial_flagged=0,
                final_flagged=0,
                refiner_engine=requested_engine,
            )

        pose_body_type = str(shot.get("pose_body_type") or "").strip().lower()
        try:
            face, hands, backend, img_size = self.inspector.inspect_image(
                image_path, cancel_check=task.check
            )
        except ColabOneCancelledError:
            raise
        except Exception as exc:
            LOGGER.info("Hand guard inspection skipped due to error: %s", exc)
            return ColabOneHandRefineOutcome(
                image_path=image_path,
                refined_count=0,
                rolled_back_count=0,
                detector_backend="error",
                initial_flagged=0,
                final_flagged=0,
                refiner_engine=requested_engine,
            )

        from .fashion_tryon import (
            is_colabone_pediatric_audience,
            resolve_colabone_effective_fashion_audience,
        )

        effective_aud = resolve_colabone_effective_fashion_audience(
            model_audience, pose_body_type=pose_body_type
        )
        is_pediatric = is_colabone_pediatric_audience(effective_aud)

        audit = evaluate_colabone_hand_proportions(
            face,
            hands,
            image_size=img_size,
            model_audience=effective_aud,
            guard_mode=mode,
            pose_body_type=pose_body_type,
            detector_backend=backend,
            ref_hand_to_face=ref_hand_to_face,
        )
        if backend == "unavailable":
            return ColabOneHandRefineOutcome(
                image_path=image_path,
                refined_count=0,
                rolled_back_count=0,
                detector_backend=backend,
                initial_flagged=0,
                final_flagged=0,
                refiner_engine=requested_engine,
            )

        targets: list[ColabOneHandIssue] = list(
            audit.flagged[:COLABONE_HAND_GUARD_MAX_HANDS_PER_SHOT]
        )
        # Mandatory pediatric exposed-hand policy: for child models, EVERY visible hand
        # (including back-view shots with visible hands!) goes through the dedicated SOTA
        # hand refiner for consistent petite child anatomy and baby-soft skin finish.
        if (
            polish_pediatric_hands
            and is_pediatric
            and len(targets) < COLABONE_HAND_GUARD_MAX_HANDS_PER_SHOT
        ):
            img_w, img_h = max(1, int(img_size[0])), max(1, int(img_size[1]))
            min_hand_span = max(24.0, min(img_w, img_h) * 0.015)
            already_targeted = {id(item.hand) for item in targets}
            for hand in audit.hands:
                if len(targets) >= COLABONE_HAND_GUARD_MAX_HANDS_PER_SHOT:
                    break
                if id(hand) in already_targeted:
                    continue
                span = max(hand.width, hand.height, hand.hand_len)
                if span < min_hand_span:
                    continue
                h2f = (
                    (hand.hand_len if hand.hand_len > 0 else max(hand.width, hand.height)) / face.height
                    if face is not None and face.height >= 8.0
                    else None
                )
                a2f = (
                    hand.effective_area / face.area
                    if face is not None and face.area >= 64.0
                    else None
                )
                palm_denom = max(hand.palm_len, hand.palm_width * 0.92)
                f2p = (
                    hand.middle_finger_len / palm_denom
                    if palm_denom >= 4.0 and hand.middle_finger_len >= 2.0
                    else None
                )
                targets.append(
                    ColabOneHandIssue(
                        hand=hand,
                        hand_to_face=h2f,
                        finger_to_palm=f2p,
                        area_to_face=a2f,
                        severity=0.0,
                        reasons=("pediatric_skin_polish",),
                    )
                )

        # Scheme B (3rd-party external API hand refiner): Colab runs CPU MediaPipe audit ONLY
        # and embeds exact face/hand bboxes into output metadata; the local Go desktop controller
        # performs the masked API edit using vault.enc keys (zero API key transmission to Colab).
        if requested_engine in ("api_openai", "api_volcengine"):
            hand_audit_meta = serialize_colabone_hand_audit_meta(
                face=face,
                hands=audit.hands,
                audit=audit,
                image_size=img_size,
                model_audience=effective_aud,
                detector_backend=backend,
                refiner_engine=requested_engine,
                refiner_pending=bool(targets),
            )
            if targets:
                api_label = (
                    "OpenAI 官方 API" if requested_engine == "api_openai" else "火山 Seedream API"
                )
                note_label = shot_label or str(shot.get("label") or shot.get("id") or "shot")
                task.note(
                    f"已标记 {len(targets)} 处手部区域交由本机 {api_label} 接力精修（{note_label} · 档位 {effective_aud}）"
                )
            return ColabOneHandRefineOutcome(
                image_path=image_path,
                refined_count=0,
                rolled_back_count=0,
                detector_backend=backend,
                initial_flagged=len(audit.flagged),
                final_flagged=len(audit.flagged),
                polished_count=0,
                refiner_engine=requested_engine,
                hand_audit=hand_audit_meta,
            )

        has_flux2 = all(
            bool(filenames.get(k))
            for k in ("flux2_dit", "flux2_clip", "flux2_vae")
        )
        has_qwen_edit = all(
            bool(filenames.get(k))
            for k in ("qwen_edit_dit", "qwen_edit_clip", "qwen_edit_vae")
        )
        has_minimax = all(
            bool(filenames.get(k))
            for k in ("minimax_dit", "minimax_clip", "minimax_vae")
        )
        if requested_engine == "colab_qwen_edit" and has_qwen_edit:
            active_engine = "colab_qwen_edit"
        elif requested_engine == "colab_flux2" and has_flux2:
            active_engine = "colab_flux2"
        elif requested_engine == "colab_minimax" and has_minimax:
            active_engine = "colab_minimax"
        elif has_qwen_edit:
            active_engine = "colab_qwen_edit"
        elif has_flux2:
            active_engine = "colab_flux2"
        elif has_minimax:
            active_engine = "colab_minimax"
        else:
            hand_audit_meta = serialize_colabone_hand_audit_meta(
                face=face,
                hands=audit.hands,
                audit=audit,
                image_size=img_size,
                model_audience=effective_aud,
                detector_backend=backend,
                refiner_engine=requested_engine,
                refiner_pending=False,
            )
            return ColabOneHandRefineOutcome(
                image_path=image_path,
                refined_count=0,
                rolled_back_count=0,
                detector_backend=backend,
                initial_flagged=len(audit.flagged),
                final_flagged=len(audit.flagged),
                refiner_engine=requested_engine,
                hand_audit=hand_audit_meta,
            )

        if not targets:
            hand_audit_meta = serialize_colabone_hand_audit_meta(
                face=face,
                hands=audit.hands,
                audit=audit,
                image_size=img_size,
                model_audience=effective_aud,
                detector_backend=backend,
                refiner_engine=active_engine,
                refiner_pending=False,
            )
            return ColabOneHandRefineOutcome(
                image_path=image_path,
                refined_count=0,
                rolled_back_count=0,
                detector_backend=backend,
                initial_flagged=0,
                final_flagged=0,
                refiner_engine=active_engine,
                hand_audit=hand_audit_meta,
            )

        if before_gpu_refine is not None:
            before_gpu_refine()

        from PIL import Image, ImageOps
        from .fashion_tryon import build_minimax_h3_tryon_workflow

        is_sota_masked_engine = active_engine in ("colab_flux2", "colab_qwen_edit")
        current_path = image_path
        current_audit = audit
        initial_asymmetry = compute_colabone_hand_asymmetry(audit.hands)
        refined_count = 0
        polished_count = 0
        rolled_back_count = 0
        shot_id = str(shot.get("id") or "shot")
        note_label = shot_label or str(shot.get("label") or shot_id)
        refine_steps = max(COLABONE_HAND_REFINE_MIN_STEPS, min(16, int(steps)))
        engine_zh = {
            "colab_flux2": "FLUX.2-dev (32B) 原生蒙版",
            "colab_qwen_edit": "Qwen-Image-Edit-2511 VLM",
            "colab_minimax": "MiniMax-H3",
        }.get(active_engine, active_engine)

        # Cluster nearby/touching hands into ONE joint two-hand pass on SOTA masked engines
        # (eliminates sequential adult-hand contamination, overlapping stitch ghosts, and
        # one-child/one-adult hand asymmetry while halving inference time!).
        if is_sota_masked_engine:
            target_groups = group_colabone_hands_for_joint_refine(
                img_size,
                targets,
                face_bbox=face.bbox if face is not None else None,
            )
        else:
            target_groups = [[iss] for iss in targets]

        for g_idx, group_issues in enumerate(target_groups, 1):
            task.check()
            # Map original group issues onto current_audit hands cleanly if a prior group updated the image.
            live_entries: list[tuple[int, ColabOneHandIssue, bool, bool, bool]] = []
            for issue in group_issues:
                is_skin_polish = issue.reasons == ("pediatric_skin_polish",)
                is_always_only = issue.reasons == ("always_refine",)
                is_prop = not is_skin_polish and not is_always_only
                if g_idx > 1 and refined_count > 0:
                    orig_idx = _find_hand_index(audit.hands, issue.hand)
                    init_to_cur = _match_hands_one_to_one(audit.hands, current_audit.hands)
                    live_idx = init_to_cur.get(orig_idx) if orig_idx is not None else None
                    if live_idx is None:
                        continue
                    live_sev_map = _issue_severity_by_hand_index(current_audit)
                    live_sev = live_sev_map.get(live_idx, 0.0)
                    if is_prop and mode == "auto" and live_sev <= 0.0:
                        continue
                    live_issue = self._find_issue_for_hand_index(current_audit, live_idx)
                    eff_issue = live_issue if (is_prop and live_issue is not None) else ColabOneHandIssue(
                        hand=current_audit.hands[live_idx],
                        hand_to_face=issue.hand_to_face,
                        finger_to_palm=issue.finger_to_palm,
                        area_to_face=issue.area_to_face,
                        severity=live_sev if is_prop else 0.0,
                        reasons=issue.reasons,
                    )
                    live_entries.append((live_idx, eff_issue, is_prop, is_skin_polish, is_always_only))
                else:
                    idx_now = _find_hand_index(current_audit.hands, issue.hand)
                    if idx_now is None:
                        continue
                    live_entries.append((idx_now, issue, is_prop, is_skin_polish, is_always_only))

            if not live_entries:
                continue

            group_is_joint = len(live_entries) >= 2
            group_has_prop = any(e[2] for e in live_entries)
            group_all_skin_polish = all(e[3] for e in live_entries)
            group_all_always_only = all(e[4] for e in live_entries)
            group_base_path = current_path
            group_base_audit = current_audit
            group_before_sev_map = _issue_severity_by_hand_index(group_base_audit)
            group_before_sevs = [
                0.0 if (e[3] or e[4]) else group_before_sev_map.get(e[0], e[1].severity)
                for e in live_entries
            ]
            group_before_max_sev = max(group_before_sevs) if group_before_sevs else 0.0
            group_before_sum_sev = sum(group_before_sevs)
            group_before_asym = compute_colabone_hand_asymmetry(group_base_audit.hands)
            # If the shot already has severe bilateral asymmetry (>0.22) and we're refining both
            # hands jointly, treat both hands as proportion targets so they redraw symmetrically.
            group_prop_flags = [
                True if (group_is_joint and group_has_prop and group_before_asym > 0.22) else e[2]
                for e in live_entries
            ]

            group_progress_range: tuple[float, float] | None = None
            if progress_range is not None:
                pr_lo, pr_hi = progress_range
                pr_span = max(0.0, pr_hi - pr_lo)
                group_progress_range = (
                    pr_lo + pr_span * ((g_idx - 1) / len(target_groups)),
                    pr_lo + pr_span * (g_idx / len(target_groups)),
                )

            if is_sota_masked_engine:
                max_attempts = (
                    COLABONE_HAND_REFINE_MAX_ATTEMPTS
                    if group_has_prop
                    else (2 if is_pediatric else 1)
                )
            else:
                max_attempts = 2 if group_has_prop else 1

            best_candidate: dict[str, Any] | None = None
            # For MiniMax legacy single-hand path, preserve iterative baseline progression.
            iter_path = group_base_path
            iter_audit = group_base_audit
            iter_target_idx = live_entries[0][0]
            iter_issue = live_entries[0][1]
            iter_hand = group_base_audit.hands[iter_target_idx]
            iter_baseline_sev = group_before_max_sev
            last_metrics_str = self._format_hand_metrics_note(live_entries[0][1])
            scope_zh = (
                "双手联合精修"
                if group_is_joint
                else f"手部 {g_idx}/{len(target_groups)}"
            )

            for attempt_idx in range(1, max_attempts + 1):
                task.check()
                temp_inputs: list[str] = []
                raw_refine_out: list[dict[str, Any]] | None = None
                try:
                    # On SOTA masked engines, always draw fresh from the crisp original group_base_path
                    # (picking best-of-3 without compounding blur from mediocre intermediate attempts).
                    src_path_for_attempt = group_base_path if is_sota_masked_engine else iter_path
                    src_audit_for_attempt = group_base_audit if is_sota_masked_engine else iter_audit
                    with Image.open(src_path_for_attempt) as cur_raw:
                        cur_raw.load()
                        base_im = ImageOps.exif_transpose(cur_raw).convert("RGB")
                    active_face = src_audit_for_attempt.face or audit.face
                    face_bbox_tuple = active_face.bbox if active_face is not None else None

                    refine_seed = (
                        int(seed) + 7919 * g_idx + 104729 * (attempt_idx - 1)
                    ) % 2_147_483_648

                    if is_sota_masked_engine:
                        attempt_hands = [src_audit_for_attempt.hands[e[0]] for e in live_entries]
                        attempt_issues = [e[1] for e in live_entries]
                        fallback_scale = 3.2 if attempt_idx == 1 else (3.5 if attempt_idx == 2 else 3.85)
                        mask_expand = 1.0 if attempt_idx == 1 else (1.08 if attempt_idx == 2 else 1.14)
                        # Feed 100% crisp un-erased orig_crop on primary attempts (zero blurry smudge
                        # pollution near sleeve cuffs); only apply cuff-locked distal erasure on final
                        # stubborn fallback attempts if earlier attempts could not shrink oversized hands.
                        use_erased_guide = bool(group_has_prop) and (
                            (active_engine == "colab_qwen_edit" and attempt_idx >= 3)
                            or (active_engine == "colab_flux2" and attempt_idx >= 2)
                        )
                        crop_box, includes_face = compute_colabone_sota_hand_crop_box(
                            base_im.size,
                            [h.bbox for h in attempt_hands],
                            face_bbox=face_bbox_tuple,
                            fallback_scale=fallback_scale,
                        )
                        render_w, render_h = compute_colabone_sota_render_size(crop_box)
                        inpaint_crop_im, diff_mask_im = prepare_colabone_sota_hand_inpaint_inputs(
                            base_im,
                            crop_box,
                            attempt_hands,
                            face=active_face,
                            proportion_flags=group_prop_flags,
                            mask_expand=mask_expand,
                            erase_flagged=use_erased_guide,
                        )
                        crop_resized = inpaint_crop_im.resize(
                            (render_w, render_h), Image.Resampling.LANCZOS
                        )
                        mask_resized = diff_mask_im.resize(
                            (render_w, render_h), Image.Resampling.BILINEAR
                        ).convert("RGB")
                        crop_local = work_dir / f"colabone_sota_hand_crop_{shot_id}_a{attempt_idx}_{g_idx}.png"
                        mask_local = work_dir / f"colabone_sota_hand_mask_{shot_id}_a{attempt_idx}_{g_idx}.png"
                        crop_resized.save(crop_local, format="PNG")
                        mask_resized.save(mask_local, format="PNG")

                        uploaded_crop = self.comfy._upload_input_file(crop_local.name, crop_local)
                        uploaded_mask = self.comfy._upload_input_file(mask_local.name, mask_local)
                        if not uploaded_crop or not uploaded_mask:
                            break
                        temp_inputs.extend([uploaded_crop, uploaded_mask])

                        sota_prompt = build_sota_hand_inpaint_prompt(
                            effective_aud,
                            attempt_issues,
                            engine=active_engine,
                            pose_body_type=pose_body_type,
                            includes_face_in_crop=includes_face,
                            skin_polish_only=(group_all_skin_polish or group_all_always_only),
                            compact_emphasis=(attempt_idx >= 2),
                            erased_guide=use_erased_guide,
                            target_hand_to_face=ref_hand_to_face,
                        )
                        if active_engine == "colab_flux2":
                            refine_graph = build_flux2_dev_hand_inpaint_workflow(
                                crop_image_name=uploaded_crop,
                                mask_image_name=uploaded_mask,
                                prompt_text=sota_prompt,
                                flux2_dit=filenames["flux2_dit"],
                                flux2_clip=filenames["flux2_clip"],
                                flux2_vae=filenames["flux2_vae"],
                                steps=COLABONE_FLUX2_HAND_STEPS,
                                guidance=(
                                    COLABONE_FLUX2_HAND_GUIDANCE
                                    if attempt_idx == 1
                                    else (5.2 if attempt_idx == 2 else 5.6)
                                ),
                                seed=refine_seed,
                                width=render_w,
                                height=render_h,
                                filename_prefix=f"colabone_flux2_hand_{shot_id}_a{attempt_idx}_{g_idx}",
                            )
                        else:
                            refine_graph = build_qwen_edit_hand_inpaint_workflow(
                                crop_image_name=uploaded_crop,
                                mask_image_name=uploaded_mask,
                                prompt_text=sota_prompt,
                                qwen_edit_dit=filenames["qwen_edit_dit"],
                                qwen_edit_clip=filenames["qwen_edit_clip"],
                                qwen_edit_vae=filenames["qwen_edit_vae"],
                                steps=COLABONE_QWEN_EDIT_HAND_STEPS,
                                cfg=(
                                    COLABONE_QWEN_EDIT_HAND_CFG
                                    if attempt_idx == 1
                                    else (5.2 if attempt_idx == 2 else 5.8)
                                ),
                                seed=refine_seed,
                                filename_prefix=f"colabone_qwen_hand_{shot_id}_a{attempt_idx}_{g_idx}",
                            )
                    else:
                        if group_has_prop:
                            scale_factor = 3.4 if attempt_idx == 1 else (3.4 if best_candidate is not None else 3.9)
                        else:
                            scale_factor = 2.8
                        crop_box = compute_colabone_hand_refine_crop_box(
                            base_im.size,
                            iter_hand.bbox,
                            scale_factor=scale_factor,
                        )
                        crop_im = prepare_colabone_hand_refine_input_crop(
                            base_im,
                            crop_box,
                            iter_hand,
                            face_bbox=face_bbox_tuple,
                            erase_oversized=group_has_prop,
                        )
                        crop_local = (
                            work_dir
                            / (
                                f"colabone_hand_crop_{shot_id}_{g_idx}.png"
                                if attempt_idx == 1
                                else f"colabone_hand_crop_{shot_id}_a{attempt_idx}_{g_idx}.png"
                            )
                        )
                        crop_im.save(crop_local, format="PNG")

                        uploaded_crop = self.comfy._upload_input_file(crop_local.name, crop_local)
                        if not uploaded_crop:
                            break
                        temp_inputs.append(uploaded_crop)

                        ref_list = [uploaded_crop]
                        has_full_shot_ref = False
                        uploaded_shot_ref = self._upload_shot_scale_ref(
                            src_path_for_attempt,
                            work_dir,
                            shot_id,
                            f"{g_idx}_a{attempt_idx}",
                            base_img=base_im,
                            erase_hand=iter_hand if group_has_prop else None,
                            face_bbox=face_bbox_tuple,
                        )
                        if uploaded_shot_ref:
                            temp_inputs.append(uploaded_shot_ref)
                            ref_list.append(uploaded_shot_ref)
                            has_full_shot_ref = True

                        has_model_ref = False
                        if primary_model_comfy_name:
                            ref_list.append(primary_model_comfy_name)
                            has_model_ref = True

                        refine_prompt = build_minimax_h3_hand_refine_prompt(
                            effective_aud,
                            iter_issue,
                            pose_body_type=pose_body_type,
                            has_model_ref=has_model_ref,
                            has_full_shot_ref=has_full_shot_ref,
                            erased_guide=group_has_prop,
                            skin_polish_only=group_all_skin_polish,
                            target_hand_to_face=ref_hand_to_face,
                        )
                        refine_graph = build_minimax_h3_tryon_workflow(
                            reference_images=ref_list,
                            prompt_text=refine_prompt,
                            width=COLABONE_HAND_REFINE_RESOLUTION,
                            height=COLABONE_HAND_REFINE_RESOLUTION,
                            minimax_dit=filenames["minimax_dit"],
                            minimax_clip=filenames["minimax_clip"],
                            minimax_vae=filenames["minimax_vae"],
                            steps=refine_steps,
                            seed=refine_seed,
                            filename_prefix=(
                                f"colabone_hand_refine_{shot_id}_{g_idx}"
                                if attempt_idx == 1
                                else f"colabone_hand_refine_{shot_id}_a{attempt_idx}_{g_idx}"
                            ),
                        )

                    if attempt_idx == 1:
                        action_zh = (
                            f"{engine_zh} 童模全露手精修"
                            if group_all_skin_polish
                            else (
                                f"{engine_zh} 手部局部精修"
                                if group_all_always_only
                                else f"{engine_zh} 手部比例重绘精修"
                            )
                        )
                        metric_suffix = f" · {last_metrics_str}" if last_metrics_str else ""
                        task.note(
                            f"{action_zh}（{note_label} · 档位 {effective_aud} · {scope_zh}{metric_suffix}）"
                        )
                    else:
                        task.note(
                            f"手部比例与对称性尚未完全收敛，执行第 {attempt_idx}/{max_attempts} 轮深度精修（{note_label} · {scope_zh}）"
                        )

                    seg_title = (
                        f"{note_label} · {scope_zh}"
                        if attempt_idx == 1
                        else f"{note_label} · {scope_zh}（第 {attempt_idx} 轮）"
                    )
                    attempt_progress_range = group_progress_range
                    if group_progress_range is not None and max_attempts > 1:
                        pr_lo, pr_hi = group_progress_range
                        pr_span = pr_hi - pr_lo
                        if max_attempts == 2:
                            pr_mid = pr_lo + pr_span * 0.55
                            attempt_progress_range = (
                                (pr_lo, pr_mid) if attempt_idx == 1 else (pr_mid, pr_hi)
                            )
                        else:
                            cuts = (0.0, 0.38, 0.72, 1.0)
                            c_lo = cuts[min(attempt_idx - 1, len(cuts) - 2)]
                            c_hi = cuts[min(attempt_idx, len(cuts) - 1)]
                            attempt_progress_range = (
                                pr_lo + pr_span * c_lo,
                                pr_lo + pr_span * c_hi,
                            )

                    raw_refine_out = self.comfy._execute_single_prompt(
                        task,
                        wf,
                        refine_graph,
                        progress_range=attempt_progress_range,
                        segment_label=seg_title,
                        save_to_store=False,
                        output_dir=work_dir,
                    )
                    task.check()
                    if not raw_refine_out:
                        continue

                    refined_patch_path = Path(raw_refine_out[0]["path"])
                    with Image.open(refined_patch_path) as patch_raw:
                        patch_raw.load()
                        patch_im = ImageOps.exif_transpose(patch_raw).convert("RGB")

                    if is_sota_masked_engine:
                        stitch_hands = [src_audit_for_attempt.hands[e[0]] for e in live_entries]
                        stitched_im = stitch_colabone_refined_hands_patch(
                            base_im,
                            patch_im,
                            crop_box,
                            stitch_hands,
                            face_bbox=face_bbox_tuple,
                            mask_expand=1.02 if attempt_idx == 1 else (1.08 if attempt_idx == 2 else 1.14),
                        )
                    else:
                        stitched_im = stitch_colabone_refined_hand_patch(
                            base_im,
                            patch_im,
                            crop_box,
                            iter_hand.bbox,
                            face_bbox=face_bbox_tuple,
                            hand_landmarks=iter_hand.landmarks,
                        )

                    candidate_path = (
                        work_dir / f"colabone_hand_stitched_{shot_id}_{g_idx}.png"
                        if attempt_idx == 1
                        else work_dir / f"colabone_hand_stitched_{shot_id}_a{attempt_idx}_{g_idx}.png"
                    )
                    stitched_im.save(candidate_path, format="PNG")

                    # Re-audit stitched candidate and enforce strict proportion + bilateral symmetry gates.
                    after_face, after_hands, after_backend, after_size = self.inspector.inspect_image(
                        candidate_path, cancel_check=task.check
                    )
                    eval_after_face = active_face if active_face is not None else after_face

                    after_audit = evaluate_colabone_hand_proportions(
                        eval_after_face,
                        after_hands,
                        image_size=after_size,
                        model_audience=effective_aud,
                        guard_mode="auto",
                        pose_body_type=pose_body_type,
                        detector_backend=after_backend,
                        ref_hand_to_face=ref_hand_to_face,
                    )

                    before_sev_map = _issue_severity_by_hand_index(src_audit_for_attempt)
                    after_sev_map = _issue_severity_by_hand_index(after_audit)
                    hand_match = _match_hands_one_to_one(src_audit_for_attempt.hands, after_audit.hands)
                    matched_after_set = set(hand_match.values())
                    group_before_indices = (
                        [e[0] for e in live_entries] if is_sota_masked_engine else [iter_target_idx]
                    )
                    group_before_idx_set = set(group_before_indices)
                    matched_group_pairs = [
                        (bi, hand_match[bi])
                        for bi in group_before_indices
                        if bi in hand_match
                    ]
                    cx0, cy0, cx1, cy1 = crop_box

                    accepted = False
                    after_max_sev = group_before_max_sev
                    after_sum_sev = group_before_sum_sev
                    after_asym = compute_colabone_hand_asymmetry(after_audit.hands)

                    if (
                        len(matched_group_pairs) == len(group_before_indices)
                        and len(after_audit.hands) >= len(src_audit_for_attempt.hands)
                        and len(hand_match) == len(src_audit_for_attempt.hands)
                    ):
                        bystanders_ok = all(
                            after_sev_map.get(ai, 0.0) <= before_sev_map.get(bi, 0.0) + 0.05
                            for bi, ai in hand_match.items()
                            if bi not in group_before_idx_set
                        )
                        unmatched_extra_ok = True
                        for ai, ah in enumerate(after_audit.hands):
                            if ai in matched_after_set:
                                continue
                            ax0, ay0, ax1, ay1 = ah.bbox
                            overlaps_crop = not (ax1 < cx0 or ax0 > cx1 or ay1 < cy0 or ay0 > cy1)
                            if overlaps_crop or after_sev_map.get(ai, 0.0) > 0.0:
                                unmatched_extra_ok = False
                                break

                        if is_sota_masked_engine:
                            metrics_ok = all(
                                _are_hand_metrics_comparable(
                                    e[1], eval_after_face, after_audit.hands[hand_match[e[0]]]
                                )
                                for e in live_entries
                            )
                        else:
                            metrics_ok = _are_hand_metrics_comparable(
                                iter_issue, eval_after_face, after_audit.hands[hand_match[iter_target_idx]]
                            )

                        # Bilateral symmetry hard gate: never accept an asymmetric one-child/one-adult pair!
                        # Enforce on joint two-hand passes AND single-group runs where the other hand is untouched.
                        symmetry_ok = True
                        if len(after_audit.hands) >= 2 and (group_is_joint or len(target_groups) == 1):
                            if group_before_asym > 0.24:
                                symmetry_ok = (
                                    after_asym <= COLABONE_HAND_BILATERAL_MAX_ASYMMETRY
                                    or after_asym <= group_before_asym - 0.04
                                )
                            else:
                                tol = 0.03 if group_is_joint else 0.06
                                symmetry_ok = after_asym <= max(
                                    COLABONE_HAND_BILATERAL_MAX_ASYMMETRY,
                                    group_before_asym + tol,
                                )

                        group_after_sevs = [after_sev_map.get(ai, 0.0) for _, ai in matched_group_pairs]
                        after_max_sev = max(group_after_sevs) if group_after_sevs else 0.0
                        after_sum_sev = sum(group_after_sevs)

                        if bystanders_ok and unmatched_extra_ok and metrics_ok and symmetry_ok:
                            if group_all_skin_polish or (mode == "always" and group_all_always_only):
                                max_polish_sev = 0.04 if group_all_skin_polish else 0.08
                                polish_ok = True
                                for bi, ai in matched_group_pairs:
                                    bh = src_audit_for_attempt.hands[bi]
                                    ah = after_audit.hands[ai]
                                    before_span = max(bh.hand_len, bh.width, bh.height, 1.0)
                                    after_span = max(ah.hand_len, ah.width, ah.height, 0.0)
                                    span_ratio = after_span / before_span
                                    if after_sev_map.get(ai, 0.0) > max_polish_sev or not (0.68 <= span_ratio <= 1.15):
                                        polish_ok = False
                                        break
                                accepted = polish_ok
                            elif is_sota_masked_engine:
                                # Strict SOTA convergence: reject noisy 10% jitter (e.g. 0.56 -> 0.50);
                                # require genuine proportion convergence (>=25-28% reduction or <=0.14).
                                if group_before_max_sev >= 0.25:
                                    accepted = (
                                        after_max_sev <= 0.14
                                        or (
                                            after_max_sev <= group_before_max_sev * 0.72
                                            and after_sum_sev <= group_before_sum_sev * 0.75
                                        )
                                    )
                                else:
                                    min_drop = 0.04 if group_before_max_sev >= 0.12 else 0.02
                                    accepted = (
                                        after_max_sev <= 0.03
                                        or after_max_sev <= group_before_max_sev - min_drop
                                    )
                            else:
                                min_drop = 0.05 if iter_baseline_sev >= 0.12 else 0.02
                                accepted = (
                                    after_max_sev <= 0.02
                                    or after_max_sev <= iter_baseline_sev - min_drop
                                )

                    if accepted:
                        cand_score = after_sum_sev + max(0.0, after_asym - 0.10) * 1.2
                        if best_candidate is None or cand_score < best_candidate["score"]:
                            best_candidate = {
                                "path": candidate_path,
                                "audit": after_audit,
                                "max_sev": after_max_sev,
                                "sum_sev": after_sum_sev,
                                "asym": after_asym,
                                "score": cand_score,
                            }
                        if not is_sota_masked_engine:
                            matched_ai = hand_match[iter_target_idx]
                            iter_path = candidate_path
                            iter_audit = after_audit
                            iter_baseline_sev = after_max_sev
                            iter_target_idx = matched_ai
                            iter_hand = after_audit.hands[matched_ai]
                            next_live_issue = self._find_issue_for_hand_index(after_audit, matched_ai)
                            if next_live_issue is not None:
                                iter_issue = next_live_issue
                        # Early-exit immediately on crisp convergence to save GPU seconds.
                        # Only check bilateral asymmetry on early-exit when refining both hands jointly
                        # (for sequential single-hand groups, the second hand is refined in the next group
                        # and guarded by the shot-level bilateral symmetry rollback net afterward).
                        if (
                            (not group_has_prop)
                            or (after_max_sev <= 0.08 and (not group_is_joint or after_asym <= 0.15))
                        ):
                            break
                except ColabOneCancelledError:
                    raise
                except Exception as exc:
                    LOGGER.info(
                        "Localized hand refinement attempt #%d skipped for %s group #%d: %s",
                        attempt_idx,
                        shot_id,
                        g_idx,
                        exc,
                    )
                finally:
                    self._cleanup_io_output(raw_refine_out)
                    self._cleanup_io_inputs(temp_inputs)

            if best_candidate is not None:
                current_path = best_candidate["path"]
                current_audit = best_candidate["audit"]
                refined_count += len(live_entries)
                if group_all_skin_polish or group_all_always_only:
                    if group_all_skin_polish:
                        polished_count += len(live_entries)
                    prefix_zh = "童模手部精修完成" if group_all_skin_polish else "手部精修完成"
                    task.note(
                        f"{engine_zh} {prefix_zh}并已通过无回退校验（{note_label} · {scope_zh}）"
                    )
                else:
                    asym_note = (
                        f" · 左右手对称差 {best_candidate['asym'] * 100:.0f}%"
                        if len(current_audit.hands) >= 2
                        else ""
                    )
                    task.note(
                        f"{engine_zh} 手部比例精修已验收（{note_label} · {scope_zh} · 异常分由 {group_before_max_sev:.2f} 降至 {best_candidate['max_sev']:.2f}{asym_note}）"
                    )
            else:
                rolled_back_count += len(live_entries)
                task.note(
                    f"手部局部精修未达到比例与对称验收标准，已自动回滚保留原成片（{note_label} · {scope_zh}）"
                )

        # Shot-level bilateral symmetry safety net: if 2 distant hands were refined in separate groups
        # and partial rollback produced a grotesque one-child/one-adult hand mismatch (>24% asymmetry,
        # >10% worse than original), roll back the entire shot to keep both hands consistent.
        if (
            len(target_groups) >= 2
            and refined_count > 0
            and len(current_audit.hands) >= 2
        ):
            final_asym = compute_colabone_hand_asymmetry(current_audit.hands)
            if final_asym > 0.24 and final_asym > initial_asymmetry + 0.10:
                current_path = image_path
                current_audit = audit
                rolled_back_count += refined_count
                refined_count = 0
                polished_count = 0
                task.note(
                    f"检测到分步修手后左右手大小严重失衡（差异 {final_asym * 100:.0f}%），已整张回滚保留原图以防大小手异常（{note_label}）"
                )

        final_audit_meta = serialize_colabone_hand_audit_meta(
            face=current_audit.face or audit.face,
            hands=current_audit.hands,
            audit=current_audit,
            image_size=img_size,
            model_audience=effective_aud,
            detector_backend=backend,
            refiner_engine=active_engine,
            refiner_pending=False,
        )
        return ColabOneHandRefineOutcome(
            image_path=current_path,
            refined_count=refined_count,
            rolled_back_count=rolled_back_count,
            detector_backend=backend,
            initial_flagged=len(audit.flagged),
            final_flagged=len(current_audit.flagged),
            polished_count=polished_count,
            refiner_engine=active_engine,
            hand_audit=final_audit_meta,
        )
