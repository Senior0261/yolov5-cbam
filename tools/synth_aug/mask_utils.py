import math
from pathlib import Path
from typing import Dict, Optional, Tuple

import cv2
import numpy as np


def read_image(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"failed to read image: {path}")
    return image


def yolo_to_xyxy(
    xc: float,
    yc: float,
    width: float,
    height: float,
    image_width: int,
    image_height: int,
) -> Tuple[int, int, int, int]:
    box_w = width * image_width
    box_h = height * image_height
    center_x = xc * image_width
    center_y = yc * image_height
    x1 = int(round(center_x - box_w / 2.0))
    y1 = int(round(center_y - box_h / 2.0))
    x2 = int(round(center_x + box_w / 2.0))
    y2 = int(round(center_y + box_h / 2.0))
    return x1, y1, x2, y2


def pad_box(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    image_width: int,
    image_height: int,
    padding: int,
) -> Tuple[int, int, int, int]:
    return (
        max(0, x1 - padding),
        max(0, y1 - padding),
        min(image_width, x2 + padding),
        min(image_height, y2 + padding),
    )


def largest_component(mask: np.ndarray) -> np.ndarray:
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if num_labels <= 1:
        return mask
    component_index = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return np.where(labels == component_index, 255, 0).astype(np.uint8)


def smooth_alpha(mask: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0:
        return mask.astype(np.float32) / 255.0
    blurred = cv2.GaussianBlur(mask, (0, 0), sigmaX=sigma, sigmaY=sigma)
    return np.clip(blurred.astype(np.float32) / 255.0, 0.0, 1.0)


def otsu_mask(crop_bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    return largest_component(mask)


def grabcut_mask(crop_bgr: np.ndarray) -> np.ndarray:
    height, width = crop_bgr.shape[:2]
    rect = (1, 1, max(1, width - 2), max(1, height - 2))
    mask = np.zeros((height, width), np.uint8)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(crop_bgr, mask, rect, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_RECT)
    mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    return largest_component(mask)


def build_soft_mask(crop_bgr: np.ndarray, method: str = "otsu", sigma: float = 1.5) -> np.ndarray:
    if method == "grabcut":
        try:
            raw_mask = grabcut_mask(crop_bgr)
        except cv2.error:
            raw_mask = otsu_mask(crop_bgr)
    else:
        raw_mask = otsu_mask(crop_bgr)
    if raw_mask.max() == 0:
        raise ValueError("mask extraction failed")
    return smooth_alpha(raw_mask, sigma=sigma)


def alpha_bbox(alpha: np.ndarray, threshold: float = 0.05) -> Optional[Tuple[int, int, int, int]]:
    ys, xs = np.where(alpha > threshold)
    if len(xs) == 0 or len(ys) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def alpha_coverage(alpha: np.ndarray) -> float:
    positive = float((alpha > 0.05).sum())
    total = float(alpha.shape[0] * alpha.shape[1])
    return 0.0 if total <= 0 else positive / total


def rgba_from_bgr_and_alpha(crop_bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
    alpha_u8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return np.dstack([rgb, alpha_u8])


def image_stats(image: np.ndarray) -> Dict[str, float]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return {
        "mean": float(gray.mean()),
        "std": float(gray.std()),
        "min": float(gray.min()),
        "max": float(gray.max()),
    }
