import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import numpy as np
import torch
from PIL import Image, ImageDraw

try:
    import tifffile
except ImportError:
    tifffile = None


VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def find_images(root: Path, skip_root: Path = None) -> List[Path]:
    images = []
    for path in root.rglob("*"):
        if skip_root and skip_root in path.parents:
            continue
        if path.is_file() and path.suffix.lower() in VALID_EXTS:
            images.append(path)
    return sorted(images)


def ensure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)


def normalize_to_uint8(arr: np.ndarray) -> np.ndarray:
    if arr.dtype == np.uint8:
        return arr
    arr = arr.astype(np.float32)
    arr_min = float(arr.min()) if arr.size else 0.0
    arr_max = float(arr.max()) if arr.size else 0.0
    if arr_max <= arr_min:
        return np.zeros_like(arr, dtype=np.uint8)
    arr = (arr - arr_min) / (arr_max - arr_min)
    arr = (arr * 255.0).clip(0, 255)
    return arr.astype(np.uint8)


def array_to_rgb_image(arr: np.ndarray) -> Image.Image:
    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)
    elif arr.ndim == 3 and arr.shape[2] == 1:
        arr = np.repeat(arr, 3, axis=2)
    elif arr.ndim == 3 and arr.shape[2] > 3:
        arr = arr[:, :, :3]
    elif arr.ndim != 3:
        raise ValueError(f"Unsupported image array shape: {arr.shape}")
    arr = normalize_to_uint8(arr)
    return Image.fromarray(arr, mode="RGB")


def load_image_rgb(image_path: Path) -> Image.Image:
    try:
        return Image.open(image_path).convert("RGB")
    except Exception:
        if image_path.suffix.lower() in {".tif", ".tiff"} and tifffile is not None:
            arr = tifffile.imread(str(image_path))
            return array_to_rgb_image(arr)
        raise


def reflect_pad_to_size(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    arr = np.array(img)
    if arr.ndim == 2:
        arr = arr[..., None]
    channels = arr.shape[2]

    pad_w = max(0, target_w - arr.shape[1])
    pad_h = max(0, target_h - arr.shape[0])

    def pad_right(a: np.ndarray, add_w: int) -> np.ndarray:
        if add_w <= 0:
            return a
        out = a
        while out.shape[1] < a.shape[1] + add_w:
            width = min(max(out.shape[1] - 1, 1), a.shape[1] + add_w - out.shape[1])
            refl = np.fliplr(out[:, -width:, :])
            out = np.concatenate([out, refl], axis=1)
        return out[:, :a.shape[1] + add_w, :]

    def pad_bottom(a: np.ndarray, add_h: int) -> np.ndarray:
        if add_h <= 0:
            return a
        out = a
        while out.shape[0] < a.shape[0] + add_h:
            height = min(max(out.shape[0] - 1, 1), a.shape[0] + add_h - out.shape[0])
            refl = np.flipud(out[-height:, :, :])
            out = np.concatenate([out, refl], axis=0)
        return out[:a.shape[0] + add_h, :, :]

    out = pad_right(arr, pad_w)
    out = pad_bottom(out, pad_h)

    if channels == 1:
        return Image.fromarray(out[:, :, 0].astype(np.uint8), mode="L")
    return Image.fromarray(out.astype(np.uint8), mode="RGB")


def sliding_positions(length: int, tile_size: int, stride: int) -> List[int]:
    if length <= tile_size:
        return [0]
    positions = list(range(0, length - tile_size + 1, stride))
    last = length - tile_size
    if positions[-1] != last:
        positions.append(last)
    return positions


def tile_image(
    img: Image.Image,
    tile_size: int,
    stride: int,
) -> List[Tuple[Image.Image, Tuple[int, int], Tuple[int, int]]]:
    width, height = img.size
    xs = sliding_positions(width, tile_size, stride)
    ys = sliding_positions(height, tile_size, stride)
    tiles = []
    for y0 in ys:
        for x0 in xs:
            crop = img.crop((x0, y0, min(x0 + tile_size, width), min(y0 + tile_size, height)))
            crop_w, crop_h = crop.size
            if crop_w != tile_size or crop_h != tile_size:
                crop = reflect_pad_to_size(crop, tile_size, tile_size)
            tiles.append((crop, (x0, y0), (crop_w, crop_h)))
    return tiles


def load_yolov5_model(model_path: str, yolov5_dir: str = None):
    if yolov5_dir and Path(yolov5_dir).exists():
        model = torch.hub.load(yolov5_dir, "custom", path=model_path, source="local")
    else:
        model = torch.hub.load("ultralytics/yolov5", "custom", path=model_path)
    return model


def model_class_names(model) -> Dict[int, str]:
    names = getattr(model, "names", None)
    if isinstance(names, dict):
        return {int(k): str(v) for k, v in names.items()}
    if isinstance(names, (list, tuple)):
        return {i: str(v) for i, v in enumerate(names)}
    return {}


def sanitize_relpath(path: Path) -> str:
    return path.as_posix().replace("/", "__")


def box_iou(box: torch.Tensor, boxes: torch.Tensor) -> torch.Tensor:
    x1 = torch.maximum(box[0], boxes[:, 0])
    y1 = torch.maximum(box[1], boxes[:, 1])
    x2 = torch.minimum(box[2], boxes[:, 2])
    y2 = torch.minimum(box[3], boxes[:, 3])

    inter_w = (x2 - x1).clamp(min=0)
    inter_h = (y2 - y1).clamp(min=0)
    inter = inter_w * inter_h

    area1 = (box[2] - box[0]).clamp(min=0) * (box[3] - box[1]).clamp(min=0)
    area2 = (boxes[:, 2] - boxes[:, 0]).clamp(min=0) * (boxes[:, 3] - boxes[:, 1]).clamp(min=0)
    union = area1 + area2 - inter
    return inter / union.clamp(min=1e-6)


def nms_indices(boxes: torch.Tensor, scores: torch.Tensor, iou_thres: float) -> List[int]:
    if boxes.numel() == 0:
        return []

    order = scores.argsort(descending=True)
    keep: List[int] = []
    while order.numel() > 0:
        current = int(order[0])
        keep.append(current)
        if order.numel() == 1:
            break
        rest = order[1:]
        ious = box_iou(boxes[current], boxes[rest])
        order = rest[ious <= iou_thres]
    return keep


def load_per_class_thresholds(path: str) -> Dict[str, float]:
    if not path:
        return {}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(k): float(v) for k, v in payload.items() if not str(k).startswith("_")}


def load_geometry_priors(path: str) -> Dict[str, dict]:
    if not path:
        return {}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(k): v for k, v in payload.items() if not str(k).startswith("_")}


def load_per_class_temperatures(path: str) -> Dict[str, float]:
    if not path:
        return {}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(k): float(v) for k, v in payload.items() if not str(k).startswith("_")}


def calibrate_confidence(confidence: float, class_name: str, temperatures: Dict[str, float]) -> float:
    temperature = temperatures.get(class_name)
    if temperature is None:
        return confidence
    return float(confidence) ** float(temperature)


def passes_geometry_prior(det: dict, image_width: int, image_height: int, priors: Dict[str, dict]) -> bool:
    prior = priors.get(det["class_name"])
    if not prior:
        return True
    box_w = max(0.0, float(det["xmax"]) - float(det["xmin"]))
    box_h = max(0.0, float(det["ymax"]) - float(det["ymin"]))
    if box_w <= 0.0 or box_h <= 0.0 or image_width <= 0 or image_height <= 0:
        return False
    area = (box_w * box_h) / float(image_width * image_height)
    aspect = box_w / box_h
    return (
        float(prior["area_p1"]) <= area <= float(prior["area_p99"])
        and float(prior["aspect_p1"]) <= aspect <= float(prior["aspect_p99"])
    )


def draw_boxes(image_path: Path, detections: List[dict], output_path: Path, class_names: Dict[int, str]):
    image = load_image_rgb(image_path)
    draw = ImageDraw.Draw(image)
    for det in detections:
        box = [det["xmin"], det["ymin"], det["xmax"], det["ymax"]]
        label = f'{class_names.get(det["class_id"], str(det["class_id"]))} {det["confidence"]:.2f}'
        draw.rectangle(box, outline=(0, 255, 0), width=3)
        text_y = max(0, det["ymin"] - 14)
        draw.text((det["xmin"], text_y), label, fill=(255, 0, 0))
    image.save(output_path)


def parse_args():
    parser = argparse.ArgumentParser(description="Tile raw images to 1024-sized patches, detect, and merge back.")
    parser.add_argument("--input_dir", required=True, help="Source image directory")
    parser.add_argument("--model_path", required=True, help="YOLOv5 weights path")
    parser.add_argument("--output_dir", required=True, help="Task output directory")
    parser.add_argument("--yolov5_dir", default=None, help="Local yolov5 repo path")
    parser.add_argument("--imgsz", type=int, default=1024, help="Model inference image size")
    parser.add_argument("--tile_size", type=int, default=1024, help="Tile size")
    parser.add_argument(
        "--stride",
        type=int,
        default=1024,
        help="Tile stride. Use 1024 to match the observed 6-set train crop grid.",
    )
    parser.add_argument("--conf_thres", type=float, default=0.25, help="Confidence threshold")
    parser.add_argument("--iou_thres", type=float, default=0.55, help="Patch-level NMS IoU threshold")
    parser.add_argument("--global_iou_thres", type=float, default=0.55, help="Image-level merge NMS IoU threshold")
    parser.add_argument("--agnostic_nms", action="store_true", help="Class-agnostic patch NMS")
    parser.add_argument("--per_class_thresholds", default="", help="JSON mapping class name to final confidence threshold")
    parser.add_argument("--per_class_temperatures", default="", help="JSON mapping class name to confidence power T")
    parser.add_argument("--geometry_priors", default="", help="JSON mapping class name to bbox geometry prior")
    parser.add_argument("--tta", action="store_true", help="Enable YOLOv5 test-time augmentation")
    parser.add_argument("--max_det", type=int, default=1000, help="Max detections per patch")
    parser.add_argument("--batch", type=int, default=4, help="Batch size for patch inference")
    parser.add_argument("--fp16", action="store_true", help="Use fp16 on CUDA")
    parser.add_argument("--device", default="", help="Torch device selection")
    parser.add_argument("--cleanup_tiles", action="store_true", help="Delete tile PNG files after merge")
    return parser.parse_args()


def main():
    args = parse_args()

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    tiles_dir = output_dir / "tiles"
    patch_vis_dir = output_dir / "patch_vis"
    image_vis_dir = output_dir / "image_vis"
    reports_dir = output_dir / "reports"
    manifest_path = reports_dir / "tile_manifest.csv"
    raw_csv_path = reports_dir / "detections_raw_global.csv"
    merged_csv_path = reports_dir / "detections_merged.csv"
    summary_path = reports_dir / "summary.json"

    assert input_dir.exists(), f"Input directory not found: {input_dir}"
    assert args.stride > 0, "stride must be > 0"
    assert args.tile_size > 0, "tile_size must be > 0"

    ensure_dir(output_dir)
    ensure_dir(tiles_dir)
    ensure_dir(patch_vis_dir)
    ensure_dir(image_vis_dir)
    ensure_dir(reports_dir)

    source_images = find_images(input_dir, skip_root=output_dir if output_dir.is_relative_to(input_dir) else None)
    if not source_images:
        print(f"[WARN] No images found under: {input_dir}")
        return

    print(f"[INFO] Found {len(source_images)} source images")
    tile_records: List[dict] = []
    tile_paths: List[Path] = []
    image_sizes: Dict[str, Tuple[int, int]] = {}

    for src_idx, image_path in enumerate(source_images):
        rel_path = image_path.relative_to(input_dir)
        safe_rel = sanitize_relpath(rel_path)
        try:
            img = load_image_rgb(image_path)
        except Exception as exc:
            print(f"[WARN] Skip unreadable image: {image_path} ({exc})")
            continue
        width, height = img.size
        image_sizes[rel_path.as_posix()] = (width, height)

        for tile_idx, (tile, (x0, y0), (crop_w, crop_h)) in enumerate(tile_image(img, args.tile_size, args.stride)):
            tile_name = f"{src_idx:05d}_{safe_rel}_x{x0}_y{y0}_t{tile_idx:03d}.png"
            tile_path = tiles_dir / tile_name
            tile.save(tile_path)
            tile_paths.append(tile_path)
            tile_records.append({
                "tile_path": str(tile_path),
                "tile_name": tile_name,
                "source_relpath": rel_path.as_posix(),
                "source_abspath": str(image_path),
                "source_width": width,
                "source_height": height,
                "x0": x0,
                "y0": y0,
                "crop_width": crop_w,
                "crop_height": crop_h,
            })

    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "tile_path", "tile_name", "source_relpath", "source_abspath", "source_width", "source_height",
                "x0", "y0", "crop_width", "crop_height"
            ])
        writer.writeheader()
        writer.writerows(tile_records)

    print(f"[INFO] Generated {len(tile_paths)} tiles")
    print("[INFO] Loading YOLOv5 model")
    model = load_yolov5_model(args.model_path, args.yolov5_dir)
    class_names = model_class_names(model)

    if args.device:
        model.to(args.device)
    use_cuda = torch.cuda.is_available() and str(args.device).lower() != "cpu"
    if use_cuda and args.fp16:
        model.half()

    model.conf = float(args.conf_thres)
    model.iou = float(args.iou_thres)
    model.agnostic = bool(args.agnostic_nms)
    model.max_det = int(args.max_det)
    per_class_thresholds = load_per_class_thresholds(args.per_class_thresholds)
    per_class_temperatures = load_per_class_temperatures(args.per_class_temperatures)
    geometry_priors = load_geometry_priors(args.geometry_priors)

    manifest_by_stem = {Path(row["tile_name"]).stem: row for row in tile_records}
    detections_by_image: Dict[str, List[dict]] = defaultdict(list)
    raw_detections: List[dict] = []

    batch_size = max(1, int(args.batch))
    with torch.no_grad():
        for start in range(0, len(tile_paths), batch_size):
            batch_paths = [str(p) for p in tile_paths[start:start + batch_size]]
            results = model(batch_paths, size=int(args.imgsz), augment=bool(args.tta))

            for file_path, det in zip(getattr(results, "files", []), results.xyxy):
                file_stem = Path(file_path).stem
                manifest = manifest_by_stem.get(file_stem)
                if manifest is None:
                    raise KeyError(f"Missing manifest for inference output: {file_path}")
                x0 = int(manifest["x0"])
                y0 = int(manifest["y0"])
                valid_w = int(manifest["crop_width"])
                valid_h = int(manifest["crop_height"])
                source_width = int(manifest["source_width"])
                source_height = int(manifest["source_height"])
                source_relpath = manifest["source_relpath"]

                if det is None or det.shape[0] == 0:
                    continue

                det_np = det.detach().cpu().numpy()
                for row in det_np:
                    xmin, ymin, xmax, ymax, conf, cls_id = row.tolist()
                    xmin = max(0.0, min(float(xmin), float(valid_w)))
                    ymin = max(0.0, min(float(ymin), float(valid_h)))
                    xmax = max(0.0, min(float(xmax), float(valid_w)))
                    ymax = max(0.0, min(float(ymax), float(valid_h)))
                    if xmax <= xmin or ymax <= ymin:
                        continue

                    gx1 = max(0.0, min(xmin + x0, float(source_width)))
                    gy1 = max(0.0, min(ymin + y0, float(source_height)))
                    gx2 = max(0.0, min(xmax + x0, float(source_width)))
                    gy2 = max(0.0, min(ymax + y0, float(source_height)))
                    if gx2 <= gx1 or gy2 <= gy1:
                        continue

                    class_name = class_names.get(int(cls_id), f"class_{int(cls_id)}")
                    calibrated_conf = calibrate_confidence(float(conf), class_name, per_class_temperatures)
                    record = {
                        "source_relpath": source_relpath,
                        "tile_name": manifest["tile_name"],
                        "class_id": int(cls_id),
                        "class_name": class_name,
                        "confidence": calibrated_conf,
                        "xmin": gx1,
                        "ymin": gy1,
                        "xmax": gx2,
                        "ymax": gy2,
                    }
                    class_threshold = per_class_thresholds.get(record["class_name"])
                    if class_threshold is not None and record["confidence"] < class_threshold:
                        continue
                    if geometry_priors and not passes_geometry_prior(record, source_width, source_height, geometry_priors):
                        continue
                    raw_detections.append(record)
                    detections_by_image[source_relpath].append(record)

            if use_cuda:
                torch.cuda.empty_cache()

    with raw_csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "source_relpath", "tile_name", "class_id", "class_name", "confidence", "xmin", "ymin", "xmax", "ymax"
            ])
        writer.writeheader()
        writer.writerows(raw_detections)

    merged_detections: List[dict] = []
    per_image_counts = {}
    for source_relpath, dets in detections_by_image.items():
        kept_for_image: List[dict] = []
        if args.agnostic_nms:
            # Plan D: when class-agnostic NMS is requested, apply it to both patch-level YOLO NMS and global tile merge.
            boxes = torch.tensor([[d["xmin"], d["ymin"], d["xmax"], d["ymax"]] for d in dets], dtype=torch.float32)
            scores = torch.tensor([d["confidence"] for d in dets], dtype=torch.float32)
            keep_idx = nms_indices(boxes, scores, args.global_iou_thres)
            for idx in keep_idx:
                kept_for_image.append(dets[idx])
        else:
            by_class: Dict[int, List[dict]] = defaultdict(list)
            for det in dets:
                by_class[det["class_id"]].append(det)

            for class_id, class_dets in by_class.items():
                boxes = torch.tensor([[d["xmin"], d["ymin"], d["xmax"], d["ymax"]] for d in class_dets], dtype=torch.float32)
                scores = torch.tensor([d["confidence"] for d in class_dets], dtype=torch.float32)
                keep_idx = nms_indices(boxes, scores, args.global_iou_thres)
                for idx in keep_idx:
                    kept_for_image.append(class_dets[idx])

        kept_for_image.sort(key=lambda d: d["confidence"], reverse=True)
        merged_detections.extend(kept_for_image)
        per_image_counts[source_relpath] = len(kept_for_image)

        src_path = input_dir / source_relpath
        vis_name = sanitize_relpath(Path(source_relpath)) + ".png"
        draw_boxes(src_path, kept_for_image, image_vis_dir / vis_name, class_names)

    with merged_csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "source_relpath", "tile_name", "class_id", "class_name", "confidence", "xmin", "ymin", "xmax", "ymax"
            ])
        writer.writeheader()
        writer.writerows(merged_detections)

    summary = {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "num_source_images": len(source_images),
        "num_tiles": len(tile_paths),
        "num_raw_global_detections": len(raw_detections),
        "num_merged_detections": len(merged_detections),
        "tile_size": args.tile_size,
        "stride": args.stride,
        "patch_nms_iou": args.iou_thres,
        "global_nms_iou": args.global_iou_thres,
        "agnostic_nms": bool(args.agnostic_nms),
        "per_class_thresholds": args.per_class_thresholds,
        "per_class_temperatures": args.per_class_temperatures,
        "tta": bool(args.tta),
        "geometry_priors": args.geometry_priors,
        "per_image_counts": per_image_counts,
    }
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.cleanup_tiles:
        for tile_path in tile_paths:
            tile_path.unlink(missing_ok=True)

    print("[OK] Done")
    print(f" - tiles: {tiles_dir}")
    print(f" - patch_vis: {patch_vis_dir}")
    print(f" - image_vis: {image_vis_dir}")
    print(f" - tile_manifest: {manifest_path}")
    print(f" - raw_global_csv: {raw_csv_path}")
    print(f" - merged_csv: {merged_csv_path}")
    print(f" - summary_json: {summary_path}")


if __name__ == "__main__":
    main()
