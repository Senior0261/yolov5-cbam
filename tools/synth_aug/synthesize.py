import argparse
import json
import random
from collections import Counter
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import cv2
import numpy as np
import yaml

from .pasters import (
    alpha_blend,
    apply_global_postprocess,
    find_paste_location,
    load_rgba,
    make_canvas_from_patches,
    transform_instance,
    yolo_label_from_box,
)


VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def load_config(path: Path) -> Dict[str, object]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def iter_images(root: Path) -> List[Path]:
    return sorted([p for p in root.iterdir() if p.is_file() and p.suffix.lower() in VALID_EXTS])


def load_class_names(dataset_root: Path) -> Dict[int, str]:
    names = {}
    in_names = False
    for raw_line in (dataset_root / "dataset.yaml").read_text(encoding="utf-8").splitlines():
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


def sample_classes(class_dirs: Sequence[Path], sample_size: int, rng: random.Random) -> List[Path]:
    if sample_size >= len(class_dirs):
        return list(class_dirs)
    return rng.sample(list(class_dirs), sample_size)


def image_path_to_label_path(image_path: Path) -> Path:
    labels_dir = image_path.parent.parent.parent / "labels" / image_path.parent.name
    return labels_dir / f"{image_path.stem}.txt"


def yolo_line_to_box(line: str, image_size: int) -> Tuple[int, int, int, int]:
    parts = line.split()
    class_id, xc, yc, ww, hh = parts
    center_x = float(xc) * image_size
    center_y = float(yc) * image_size
    box_w = float(ww) * image_size
    box_h = float(hh) * image_size
    x1 = int(round(center_x - box_w / 2.0))
    y1 = int(round(center_y - box_h / 2.0))
    x2 = int(round(center_x + box_w / 2.0))
    y2 = int(round(center_y + box_h / 2.0))
    return x1, y1, x2, y2


def load_base_labels(image_path: Path, image_size: int) -> Tuple[List[str], List[Tuple[int, int, int, int]]]:
    label_path = image_path_to_label_path(image_path)
    if not label_path.exists():
        return [], []
    label_lines = [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    label_boxes = [yolo_line_to_box(line, image_size) for line in label_lines if len(line.split()) == 5]
    return label_lines, label_boxes


def choose_background(config: Dict[str, object], rng: random.Random) -> Tuple[np.ndarray, List[str], List[Tuple[int, int, int, int]], str]:
    mode = config["mode"]
    image_size = int(config.get("image_size", 1024))
    if mode == "mode1":
        base_images = iter_images(Path(config["base_images_dir"]))
        image_path = rng.choice(base_images)
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"failed to read base image: {image_path}")
        if image.shape[:2] != (image_size, image_size):
            image = cv2.resize(image, (image_size, image_size), interpolation=cv2.INTER_LINEAR)
        base_label_lines, base_boxes = load_base_labels(image_path, image_size)
        return image, base_label_lines, base_boxes, str(image_path)

    if mode in {"mode2", "mode3"}:
        patch_size = int(config["patch_size"])
        grid_size = image_size // patch_size
        patch_bank = iter_images(Path(config["bg_bank_root"]) / str(patch_size))
        patch_paths = [rng.choice(patch_bank) for _ in range(grid_size * grid_size)]
        canvas = make_canvas_from_patches(patch_paths, (grid_size, grid_size), patch_size)
        base_label_lines: List[str] = []
        base_boxes: List[Tuple[int, int, int, int]] = []
        base_image_path = ""
        if mode == "mode3":
            base_images = iter_images(Path(config["base_images_dir"]))
            image_path = rng.choice(base_images)
            base = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if base is None:
                raise ValueError(f"failed to read base image: {image_path}")
            if base.shape[:2] != (image_size, image_size):
                base = cv2.resize(base, (image_size, image_size), interpolation=cv2.INTER_LINEAR)
            canvas = cv2.addWeighted(base, 0.35, canvas, 0.65, 0.0)
            base_label_lines, base_boxes = load_base_labels(image_path, image_size)
            base_image_path = str(image_path)
        return canvas, base_label_lines, base_boxes, base_image_path
    raise ValueError(f"unsupported mode: {mode}")


def main():
    args = parse_args()
    config = load_config(Path(args.config).resolve())
    output_root = Path(args.output_root).resolve()
    images_dir = output_root / "images"
    labels_dir = output_root / "labels"
    preview_dir = output_root / "preview"
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    preview_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    np.random.seed(args.seed)

    bacteria_bank_root = Path(config["bacteria_bank_root"]).resolve()
    dataset_root = Path(config["dataset_root"]).resolve()
    class_dirs = sorted([p for p in bacteria_bank_root.iterdir() if p.is_dir() and p.name.startswith("class_")])
    class_names = load_class_names(dataset_root)
    per_class_instances = {class_dir: sorted(class_dir.glob("*.png")) for class_dir in class_dirs}
    usage_counter = Counter()
    meta_records = []

    image_size = int(config.get("image_size", 1024))
    min_instances = int(config.get("min_instances", 3))
    max_instances = int(config.get("max_instances", 12))

    for index in range(args.count):
        canvas, base_label_lines, protected_boxes, base_image_path = choose_background(config, rng)
        existing_boxes = list(protected_boxes)
        labels = list(base_label_lines)
        used_classes = []
        n_instances = rng.randint(min_instances, max_instances)
        n_classes = rng.randint(int(config.get("min_classes", 2)), int(config.get("max_classes", 5)))
        selected_class_dirs = sample_classes(class_dirs, n_classes, rng)

        for _ in range(n_instances):
            selected_class_dirs.sort(key=lambda item: usage_counter[item.name])
            class_dir = rng.choice(selected_class_dirs[: max(1, min(3, len(selected_class_dirs)))])
            instance_path = rng.choice(per_class_instances[class_dir])
            rgba = load_rgba(instance_path)
            transformed = transform_instance(
                rgba,
                scale_range=tuple(config.get("scale_range", [0.8, 1.2])),
                rotate_range=tuple(config.get("rotate_range", [0.0, 360.0])),
                brightness_jitter=float(config.get("brightness_jitter", 0.15)),
                contrast_jitter=float(config.get("contrast_jitter", 0.15)),
                enable_flip=bool(config.get("enable_flip", True)),
                rng=rng,
            )
            location = find_paste_location(
                canvas.shape,
                transformed.shape,
                [box for box in existing_boxes if box not in protected_boxes],
                max_iou=float(config.get("max_iou", 0.3)),
                num_trials=int(config.get("position_trials", 30)),
                rng=rng,
                protected_boxes=protected_boxes,
                protected_max_iou=float(config.get("protected_max_iou", 0.0)),
            )
            if location is None:
                continue
            x, y = location
            canvas, pasted_box = alpha_blend(canvas, transformed, x, y)
            if pasted_box is None:
                continue
            class_id = int(class_dir.name.split("_")[1])
            labels.append(yolo_label_from_box(pasted_box, class_id, (image_size, image_size)))
            existing_boxes.append(pasted_box)
            used_classes.append(class_id)
            usage_counter[class_dir.name] += 1

        canvas = apply_global_postprocess(
            canvas,
            noise_sigma=float(config.get("noise_sigma", 2.0)),
            blur_prob=float(config.get("blur_prob", 0.5)),
            rng=rng,
        )

        stem = f"{config['mode']}_{index + 1:06d}"
        image_path = images_dir / f"{stem}.jpg"
        label_path = labels_dir / f"{stem}.txt"
        cv2.imwrite(str(image_path), canvas)
        label_path.write_text("\n".join(labels), encoding="utf-8")

        meta_records.append(
            {
                "stem": stem,
                "mode": config["mode"],
                "seed": args.seed,
                "base_image": base_image_path,
                "base_label_count": len(base_label_lines),
                "n_instances_requested": n_instances,
                "n_instances_kept": len(labels) - len(base_label_lines),
                "total_label_count": len(labels),
                "classes_used": used_classes,
            }
        )

    (output_root / "meta.json").write_text(json.dumps(meta_records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output_root": str(output_root),
                "count": args.count,
                "mode": config["mode"],
                "class_usage": dict(usage_counter),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
