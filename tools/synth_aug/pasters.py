import math
import random
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from .mask_utils import alpha_bbox


def load_rgba(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError(f"failed to read RGBA image: {path}")
    if image.ndim != 3 or image.shape[2] != 4:
        raise ValueError(f"expected RGBA image, got shape={image.shape} from {path}")
    return image


def apply_brightness_contrast(rgb: np.ndarray, brightness: float, contrast: float) -> np.ndarray:
    image = rgb.astype(np.float32) / 255.0
    image = (image - 0.5) * contrast + 0.5 + brightness
    image = np.clip(image, 0.0, 1.0)
    return (image * 255.0).astype(np.uint8)


def transform_instance(
    rgba: np.ndarray,
    scale_range: Tuple[float, float],
    rotate_range: Tuple[float, float],
    brightness_jitter: float,
    contrast_jitter: float,
    enable_flip: bool,
    rng: random.Random,
) -> np.ndarray:
    image = rgba.copy()
    if enable_flip and rng.random() < 0.5:
        image = cv2.flip(image, 1)
    if enable_flip and rng.random() < 0.5:
        image = cv2.flip(image, 0)

    angle = rng.uniform(*rotate_range)
    scale = rng.uniform(*scale_range)
    height, width = image.shape[:2]
    center = (width / 2.0, height / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, scale)
    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])
    new_width = max(1, int(round((height * sin) + (width * cos))))
    new_height = max(1, int(round((height * cos) + (width * sin))))
    matrix[0, 2] += (new_width / 2.0) - center[0]
    matrix[1, 2] += (new_height / 2.0) - center[1]
    transformed = cv2.warpAffine(
        image,
        matrix,
        (new_width, new_height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )

    brightness = rng.uniform(-brightness_jitter, brightness_jitter)
    contrast = 1.0 + rng.uniform(-contrast_jitter, contrast_jitter)
    transformed[:, :, :3] = apply_brightness_contrast(transformed[:, :, :3], brightness, contrast)
    return transformed


def alpha_blend(canvas_bgr: np.ndarray, rgba: np.ndarray, x: int, y: int) -> Tuple[np.ndarray, Optional[Tuple[int, int, int, int]]]:
    overlay_h, overlay_w = rgba.shape[:2]
    canvas_h, canvas_w = canvas_bgr.shape[:2]
    x1 = max(0, x)
    y1 = max(0, y)
    x2 = min(canvas_w, x + overlay_w)
    y2 = min(canvas_h, y + overlay_h)
    if x1 >= x2 or y1 >= y2:
        return canvas_bgr, None

    src_x1 = x1 - x
    src_y1 = y1 - y
    src_x2 = src_x1 + (x2 - x1)
    src_y2 = src_y1 + (y2 - y1)

    overlay = rgba[src_y1:src_y2, src_x1:src_x2]
    alpha = overlay[:, :, 3:4].astype(np.float32) / 255.0
    if float(alpha.max()) <= 0.0:
        return canvas_bgr, None

    overlay_bgr = cv2.cvtColor(overlay[:, :, :3], cv2.COLOR_RGB2BGR)
    region = canvas_bgr[y1:y2, x1:x2].astype(np.float32)
    blended = overlay_bgr.astype(np.float32) * alpha + region * (1.0 - alpha)
    canvas_bgr[y1:y2, x1:x2] = np.clip(blended, 0, 255).astype(np.uint8)

    alpha_box = alpha_bbox(alpha[:, :, 0])
    if alpha_box is None:
        return canvas_bgr, None
    ax1, ay1, ax2, ay2 = alpha_box
    return canvas_bgr, (x1 + ax1, y1 + ay1, x1 + ax2, y1 + ay2)


def box_iou(box_a: Tuple[int, int, int, int], box_b: Tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter_w = max(0, ix2 - ix1)
    inter_h = max(0, iy2 - iy1)
    inter = inter_w * inter_h
    if inter <= 0:
        return 0.0
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    union = area_a + area_b - inter
    return 0.0 if union <= 0 else inter / union


def boxes_overlap(box_a: Tuple[int, int, int, int], box_b: Tuple[int, int, int, int]) -> bool:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    return max(ax1, bx1) < min(ax2, bx2) and max(ay1, by1) < min(ay2, by2)


def find_paste_location(
    canvas_shape: Tuple[int, int, int],
    overlay_shape: Tuple[int, int, int],
    existing_boxes: Sequence[Tuple[int, int, int, int]],
    max_iou: float,
    num_trials: int,
    rng: random.Random,
    protected_boxes: Optional[Sequence[Tuple[int, int, int, int]]] = None,
    protected_max_iou: float = 0.0,
) -> Optional[Tuple[int, int]]:
    canvas_h, canvas_w = canvas_shape[:2]
    overlay_h, overlay_w = overlay_shape[:2]
    if overlay_h > canvas_h or overlay_w > canvas_w:
        return None

    for _ in range(num_trials):
        x = rng.randint(0, max(0, canvas_w - overlay_w))
        y = rng.randint(0, max(0, canvas_h - overlay_h))
        candidate = (x, y, x + overlay_w, y + overlay_h)
        if protected_boxes and any(box_iou(candidate, protected) > protected_max_iou for protected in protected_boxes):
            continue
        if protected_boxes and protected_max_iou <= 0.0 and any(boxes_overlap(candidate, protected) for protected in protected_boxes):
            continue
        if max_iou <= 0.0 and any(boxes_overlap(candidate, existing) for existing in existing_boxes):
            continue
        if all(box_iou(candidate, existing) < max_iou for existing in existing_boxes):
            return x, y
    return None


def make_canvas_from_patches(
    patch_paths: Sequence[Path],
    patch_grid: Tuple[int, int],
    patch_size: int,
) -> np.ndarray:
    rows, cols = patch_grid
    canvas = np.zeros((rows * patch_size, cols * patch_size, 3), dtype=np.uint8)
    index = 0
    for row in range(rows):
        for col in range(cols):
            patch = cv2.imread(str(patch_paths[index]), cv2.IMREAD_COLOR)
            if patch is None:
                raise ValueError(f"failed to read background patch: {patch_paths[index]}")
            if patch.shape[:2] != (patch_size, patch_size):
                patch = cv2.resize(patch, (patch_size, patch_size), interpolation=cv2.INTER_LINEAR)
            y1 = row * patch_size
            y2 = y1 + patch_size
            x1 = col * patch_size
            x2 = x1 + patch_size
            canvas[y1:y2, x1:x2] = patch
            index += 1
    return feather_patch_boundaries(canvas, patch_size, feather=16)


def feather_patch_boundaries(canvas: np.ndarray, patch_size: int, feather: int) -> np.ndarray:
    output = canvas.astype(np.float32)
    height, width = canvas.shape[:2]
    for x in range(patch_size, width, patch_size):
        left = max(0, x - feather)
        right = min(width, x + feather)
        if right <= left:
            continue
        blend = np.linspace(0.0, 1.0, right - left, dtype=np.float32).reshape(1, -1, 1)
        mixed = output[:, left:right, :] * (1.0 - blend) + output[:, left:right, :][:, ::-1, :] * blend
        output[:, left:right, :] = mixed
    for y in range(patch_size, height, patch_size):
        top = max(0, y - feather)
        bottom = min(height, y + feather)
        if bottom <= top:
            continue
        blend = np.linspace(0.0, 1.0, bottom - top, dtype=np.float32).reshape(-1, 1, 1)
        mixed = output[top:bottom, :, :] * (1.0 - blend) + output[top:bottom, :, :][::-1, :, :] * blend
        output[top:bottom, :, :] = mixed
    return np.clip(output, 0, 255).astype(np.uint8)


def apply_global_postprocess(
    image_bgr: np.ndarray,
    noise_sigma: float,
    blur_prob: float,
    rng: random.Random,
) -> np.ndarray:
    image = image_bgr.astype(np.float32)
    if noise_sigma > 0:
        noise = rng.normalvariate(0.0, noise_sigma)
        noise_map = np.random.normal(loc=noise, scale=noise_sigma, size=image.shape).astype(np.float32)
        image = image + noise_map
    image = np.clip(image, 0, 255).astype(np.uint8)
    if rng.random() < blur_prob:
        kernel = rng.choice([3, 5])
        image = cv2.GaussianBlur(image, (kernel, kernel), sigmaX=0.8)
    return image


def yolo_label_from_box(box: Tuple[int, int, int, int], class_id: int, image_size: Tuple[int, int]) -> str:
    x1, y1, x2, y2 = box
    image_h, image_w = image_size
    width = max(1, x2 - x1)
    height = max(1, y2 - y1)
    xc = (x1 + x2) / 2.0 / image_w
    yc = (y1 + y2) / 2.0 / image_h
    ww = width / image_w
    hh = height / image_h
    return f"{class_id} {xc:.6f} {yc:.6f} {ww:.6f} {hh:.6f}"
