import argparse
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

import cv2
import numpy as np


VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--split", default="train")
    parser.add_argument(
        "--target-class",
        action="append",
        required=True,
        help="Target image count spec like aju=280 or 1=280. Repeat per class.",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--jpeg-quality", type=int, default=95)
    parser.add_argument("--skip-copy", action="store_true")
    return parser.parse_args()


def load_dataset_yaml_lines(dataset_root: Path) -> List[str]:
    return dataset_root.joinpath("dataset.yaml").read_text(encoding="utf-8").splitlines()


def load_names(dataset_root: Path) -> Dict[int, str]:
    names: Dict[int, str] = {}
    in_names = False
    for raw_line in load_dataset_yaml_lines(dataset_root):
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


def load_yolo_labels(label_path: Path, width: int, height: int) -> Tuple[List[int], List[Tuple[float, float, float, float]]]:
    classes: List[int] = []
    boxes: List[Tuple[float, float, float, float]] = []
    for raw_line in label_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 5:
            continue
        class_id = int(parts[0])
        xc, yc, box_w, box_h = map(float, parts[1:])
        x1 = (xc - box_w / 2.0) * width
        y1 = (yc - box_h / 2.0) * height
        x2 = (xc + box_w / 2.0) * width
        y2 = (yc + box_h / 2.0) * height
        classes.append(class_id)
        boxes.append((x1, y1, x2, y2))
    return classes, boxes


def dump_yolo_labels(
    label_path: Path,
    classes: Sequence[int],
    boxes: Sequence[Tuple[float, float, float, float]],
    width: int,
    height: int,
):
    lines = []
    for class_id, (x1, y1, x2, y2) in zip(classes, boxes):
        x1 = min(max(x1, 0.0), float(width))
        x2 = min(max(x2, 0.0), float(width))
        y1 = min(max(y1, 0.0), float(height))
        y2 = min(max(y2, 0.0), float(height))
        box_w = max(0.0, x2 - x1)
        box_h = max(0.0, y2 - y1)
        if box_w <= 1.0 or box_h <= 1.0:
            continue
        xc = (x1 + x2) / 2.0 / width
        yc = (y1 + y2) / 2.0 / height
        ww = box_w / width
        hh = box_h / height
        lines.append(f"{class_id} {xc:.6f} {yc:.6f} {ww:.6f} {hh:.6f}")
    label_path.write_text("\n".join(lines), encoding="utf-8")


def iter_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if path.is_file():
            yield path


def link_or_copy(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return
    try:
        dst.hardlink_to(src)
    except OSError:
        shutil.copy2(src, dst)


def copy_dataset_tree(input_root: Path, output_root: Path):
    output_root.mkdir(parents=True, exist_ok=True)
    for path in iter_files(input_root):
        link_or_copy(path, output_root / path.relative_to(input_root))


def parse_target_specs(specs: Sequence[str], class_names: Dict[int, str]) -> Dict[int, int]:
    name_to_id = {name: class_id for class_id, name in class_names.items()}
    targets: Dict[int, int] = {}
    for spec in specs:
        if "=" not in spec:
            raise ValueError(f"invalid target spec: {spec}")
        key, raw_value = spec.split("=", 1)
        key = key.strip()
        target_count = int(raw_value.strip())
        class_id = int(key) if key.isdigit() else name_to_id[key]
        targets[class_id] = target_count
    return targets


def transform_boxes_hflip(boxes: Sequence[Tuple[float, float, float, float]], width: int):
    return [(width - x2, y1, width - x1, y2) for x1, y1, x2, y2 in boxes]


def transform_boxes_vflip(boxes: Sequence[Tuple[float, float, float, float]], height: int):
    return [(x1, height - y2, x2, height - y1) for x1, y1, x2, y2 in boxes]


def transform_boxes_rot90(boxes: Sequence[Tuple[float, float, float, float]], width: int, height: int):
    return [(height - y2, x1, height - y1, x2) for x1, y1, x2, y2 in boxes]


def transform_boxes_rot180(boxes: Sequence[Tuple[float, float, float, float]], width: int, height: int):
    return [(width - x2, height - y2, width - x1, height - y1) for x1, y1, x2, y2 in boxes]


def transform_boxes_rot270(boxes: Sequence[Tuple[float, float, float, float]], width: int, height: int):
    return [(y1, width - x2, y2, width - x1) for x1, y1, x2, y2 in boxes]


def apply_geom(
    image: np.ndarray,
    boxes: Sequence[Tuple[float, float, float, float]],
    recipe: str,
) -> Tuple[np.ndarray, List[Tuple[float, float, float, float]]]:
    height, width = image.shape[:2]
    if recipe == "hflip":
        return cv2.flip(image, 1), list(transform_boxes_hflip(boxes, width))
    if recipe == "vflip":
        return cv2.flip(image, 0), list(transform_boxes_vflip(boxes, height))
    if recipe == "rot90":
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE), list(transform_boxes_rot90(boxes, width, height))
    if recipe == "rot180":
        return cv2.rotate(image, cv2.ROTATE_180), list(transform_boxes_rot180(boxes, width, height))
    if recipe == "rot270":
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE), list(
            transform_boxes_rot270(boxes, width, height)
        )
    if recipe == "rot90_hflip":
        rotated, rotated_boxes = apply_geom(image, boxes, "rot90")
        return apply_geom(rotated, rotated_boxes, "hflip")
    if recipe == "rot90_vflip":
        rotated, rotated_boxes = apply_geom(image, boxes, "rot90")
        return apply_geom(rotated, rotated_boxes, "vflip")
    raise ValueError(f"unsupported recipe: {recipe}")


def jitter_image(image: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    out = image.astype(np.float32)
    alpha = float(rng.uniform(0.9, 1.12))
    beta = float(rng.uniform(-14.0, 14.0))
    out = out * alpha + beta

    if rng.random() < 0.7:
        hsv = cv2.cvtColor(out.clip(0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] *= float(rng.uniform(0.9, 1.15))
        hsv[:, :, 2] *= float(rng.uniform(0.9, 1.12))
        out = cv2.cvtColor(hsv.clip(0, 255).astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)

    if rng.random() < 0.25:
        ksize = 3 if rng.random() < 0.8 else 5
        out = cv2.GaussianBlur(out, (ksize, ksize), 0)

    if rng.random() < 0.3:
        noise = rng.normal(0.0, rng.uniform(1.0, 4.0), size=out.shape)
        out = out + noise

    return out.clip(0, 255).astype(np.uint8)


def choose_augmented_stem(source_stem: str, class_name: str, index: int) -> str:
    return f"{source_stem}__aug_{class_name}_{index:04d}"


def collect_single_class_samples(
    dataset_root: Path,
    split: str,
) -> Tuple[Dict[int, List[dict]], Counter, Counter, int]:
    images_dir = dataset_root / "images" / split
    labels_dir = dataset_root / "labels" / split
    samples_by_class: Dict[int, List[dict]] = defaultdict(list)
    image_count_by_class: Counter = Counter()
    object_count_by_class: Counter = Counter()
    invalid_multi_class = 0

    for label_path in sorted(labels_dir.glob("*.txt")):
        try:
            image_path = find_image_for_stem(images_dir, label_path.stem)
        except FileNotFoundError:
            continue
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            continue
        height, width = image.shape[:2]
        classes, boxes = load_yolo_labels(label_path, width, height)
        if not classes:
            continue
        unique_classes = sorted(set(classes))
        if len(unique_classes) != 1:
            invalid_multi_class += 1
            continue
        class_id = unique_classes[0]
        image_count_by_class[class_id] += 1
        object_count_by_class[class_id] += len(classes)
        samples_by_class[class_id].append(
            {
                "image_path": image_path,
                "label_path": label_path,
                "width": width,
                "height": height,
                "classes": classes,
                "boxes": boxes,
            }
        )

    return samples_by_class, image_count_by_class, object_count_by_class, invalid_multi_class


def main():
    args = parse_args()
    input_root = Path(args.input_root).resolve()
    output_root = Path(args.output_root).resolve()
    if output_root == input_root:
        raise ValueError("output_root must differ from input_root")
    class_names = load_names(input_root)
    targets = parse_target_specs(args.target_class, class_names)

    if not args.skip_copy:
        copy_dataset_tree(input_root, output_root)
    else:
        output_root.mkdir(parents=True, exist_ok=True)

    samples_by_class, image_count_by_class, object_count_by_class, invalid_multi_class = collect_single_class_samples(
        input_root, args.split
    )

    images_dir = output_root / "images" / args.split
    labels_dir = output_root / "labels" / args.split
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(args.seed)
    recipes = ["hflip", "vflip", "rot90", "rot180", "rot270", "rot90_hflip", "rot90_vflip"]
    created = []
    created_count_by_class: Counter = Counter()

    for class_id, target_count in sorted(targets.items()):
        class_name = class_names[class_id]
        existing = image_count_by_class[class_id]
        needed = max(0, target_count - existing)
        if needed == 0:
            continue
        source_samples = samples_by_class[class_id]
        if not source_samples:
            raise ValueError(f"class {class_id} ({class_name}) has no eligible source samples")

        for index in range(needed):
            sample = source_samples[index % len(source_samples)]
            recipe = recipes[index % len(recipes)]
            image = cv2.imread(str(sample["image_path"]), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError(f"failed to read image: {sample['image_path']}")
            aug_image, aug_boxes = apply_geom(image, sample["boxes"], recipe)
            aug_image = jitter_image(aug_image, rng)
            out_height, out_width = aug_image.shape[:2]
            stem = choose_augmented_stem(sample["image_path"].stem, class_name, index + 1)
            image_ext = sample["image_path"].suffix.lower()
            out_image_path = images_dir / f"{stem}{image_ext}"
            out_label_path = labels_dir / f"{stem}.txt"

            if image_ext in {".jpg", ".jpeg"}:
                ok = cv2.imwrite(str(out_image_path), aug_image, [int(cv2.IMWRITE_JPEG_QUALITY), args.jpeg_quality])
            else:
                ok = cv2.imwrite(str(out_image_path), aug_image)
            if not ok:
                raise ValueError(f"failed to write image: {out_image_path}")
            dump_yolo_labels(out_label_path, sample["classes"], aug_boxes, out_width, out_height)

            created_count_by_class[class_id] += 1
            created.append(
                {
                    "class_id": class_id,
                    "class_name": class_name,
                    "source_image": str(sample["image_path"]),
                    "source_label": str(sample["label_path"]),
                    "output_image": str(out_image_path),
                    "output_label": str(out_label_path),
                    "recipe": recipe,
                }
            )

    summary = {
        "input_root": str(input_root),
        "output_root": str(output_root),
        "split": args.split,
        "targets": {class_names[class_id]: target for class_id, target in sorted(targets.items())},
        "original_single_class_image_counts": {class_names[k]: int(v) for k, v in sorted(image_count_by_class.items())},
        "original_object_counts": {class_names[k]: int(v) for k, v in sorted(object_count_by_class.items())},
        "created_image_counts": {class_names[k]: int(v) for k, v in sorted(created_count_by_class.items())},
        "final_image_counts": {
            class_names[k]: int(image_count_by_class[k] + created_count_by_class[k]) for k in sorted(image_count_by_class)
        },
        "invalid_multi_class_files": invalid_multi_class,
        "created_total": len(created),
    }
    (output_root / "_minority_aug_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_root / "_minority_aug_manifest.json").write_text(
        json.dumps(created, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
