import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np

from .mask_utils import (
    alpha_coverage,
    build_soft_mask,
    pad_box,
    read_image,
    rgba_from_bgr_and_alpha,
    yolo_to_xyxy,
)


VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True)
    parser.add_argument("--split", default="train")
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--padding-min", type=int, default=4)
    parser.add_argument("--padding-max", type=int, default=8)
    parser.add_argument("--min-area", type=float, default=400.0)
    parser.add_argument("--mask-min-coverage", type=float, default=0.3)
    parser.add_argument("--min-per-class", type=int, default=200)
    parser.add_argument("--preview-per-class", type=int, default=20)
    parser.add_argument("--mask-method", choices=["otsu", "grabcut"], default="otsu")
    return parser.parse_args()


def load_names(dataset_root: Path) -> Dict[int, str]:
    names: Dict[int, str] = {}
    dataset_yaml = dataset_root / "dataset.yaml"
    in_names = False
    for raw_line in dataset_yaml.read_text(encoding="utf-8").splitlines():
        line = raw_line.rstrip()
        if line.strip() == "names:":
            in_names = True
            continue
        if not in_names:
            continue
        if not line.startswith("  "):
            break
        key, value = line.strip().split(":", 1)
        names[int(key.strip())] = value.strip()
    return names


def find_image_for_stem(images_dir: Path, stem: str) -> Path:
    for ext in VALID_EXTS:
        path = images_dir / f"{stem}{ext}"
        if path.exists():
            return path
    raise FileNotFoundError(f"no image found for stem={stem}")


def save_preview_grid(instance_paths: List[Path], output_path: Path):
    if not instance_paths:
        return
    tile_size = 128
    cols = min(5, len(instance_paths))
    rows = int(np.ceil(len(instance_paths) / cols))
    canvas = np.zeros((rows * tile_size, cols * tile_size, 4), dtype=np.uint8)
    for idx, path in enumerate(instance_paths):
        row = idx // cols
        col = idx % cols
        image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if image is None:
            continue
        image = cv2.resize(image, (tile_size, tile_size), interpolation=cv2.INTER_AREA)
        y1 = row * tile_size
        y2 = y1 + tile_size
        x1 = col * tile_size
        x2 = x1 + tile_size
        canvas[y1:y2, x1:x2] = image
    cv2.imwrite(str(output_path), canvas)


def main():
    args = parse_args()
    dataset_root = Path(args.dataset_root).resolve()
    images_dir = dataset_root / "images" / args.split
    labels_dir = dataset_root / "labels" / args.split
    output_root = Path(args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    class_names = load_names(dataset_root)
    counts = Counter()
    previews = defaultdict(list)
    warnings = []

    for class_id, class_name in class_names.items():
        (output_root / f"class_{class_id}_{class_name}").mkdir(parents=True, exist_ok=True)

    label_files = sorted(labels_dir.glob("*.txt"))
    for label_file in label_files:
        stem = label_file.stem
        try:
            image_path = find_image_for_stem(images_dir, stem)
        except FileNotFoundError:
            warnings.append(f"skip label without matching image: {label_file.name}")
            continue
        image = read_image(image_path)
        image_h, image_w = image.shape[:2]
        lines = [line.strip() for line in label_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        for box_index, line in enumerate(lines):
            parts = line.split()
            if len(parts) != 5:
                continue
            class_id = int(parts[0])
            xc, yc, width, height = map(float, parts[1:])
            x1, y1, x2, y2 = yolo_to_xyxy(xc, yc, width, height, image_w, image_h)
            area = max(0, x2 - x1) * max(0, y2 - y1)
            if area < args.min_area:
                continue
            aspect_ratio = (x2 - x1) / max(1.0, (y2 - y1))
            if aspect_ratio > 6.0 or aspect_ratio < (1.0 / 6.0):
                continue
            padding = args.padding_min + (box_index % max(1, args.padding_max - args.padding_min + 1))
            px1, py1, px2, py2 = pad_box(x1, y1, x2, y2, image_w, image_h, padding)
            crop = image[py1:py2, px1:px2]
            if crop.size == 0:
                continue
            try:
                alpha = build_soft_mask(crop, method=args.mask_method)
            except ValueError:
                continue
            coverage = alpha_coverage(alpha)
            if coverage < args.mask_min_coverage:
                continue
            rgba = rgba_from_bgr_and_alpha(crop, alpha)
            class_name = class_names[class_id]
            class_dir = output_root / f"class_{class_id}_{class_name}"
            item_stem = f"{counts[class_id] + 1:06d}"
            rgba_path = class_dir / f"{item_stem}.png"
            meta_path = class_dir / f"{item_stem}.json"
            cv2.imwrite(str(rgba_path), cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
            meta = {
                "src_img": str(image_path),
                "src_label": str(label_file),
                "orig_bbox": [x1, y1, x2, y2],
                "padded_bbox": [px1, py1, px2, py2],
                "width": int(rgba.shape[1]),
                "height": int(rgba.shape[0]),
                "area": float(area),
                "aspect_ratio": float(aspect_ratio),
                "mask_coverage": float(coverage),
            }
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            counts[class_id] += 1
            if len(previews[class_id]) < args.preview_per_class:
                previews[class_id].append(rgba_path)

    preview_dir = output_root / "_preview"
    preview_dir.mkdir(exist_ok=True)
    for class_id, class_name in class_names.items():
        if counts[class_id] < args.min_per_class:
            warnings.append(
                f"class {class_id} ({class_name}) only kept {counts[class_id]} instances; below target {args.min_per_class}"
            )
        save_preview_grid(previews[class_id], preview_dir / f"class_{class_id}_{class_name}.png")

    summary = {
        "dataset_root": str(dataset_root),
        "split": args.split,
        "output_root": str(output_root),
        "counts": {str(k): int(v) for k, v in counts.items()},
        "warnings": warnings,
    }
    (output_root / "_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
