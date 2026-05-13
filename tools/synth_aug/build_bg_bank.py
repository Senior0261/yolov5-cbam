import argparse
import json
from pathlib import Path
from typing import Dict, Iterable, List

import cv2
import numpy as np
import torch

from .mask_utils import image_stats


VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--weights", default="")
    parser.add_argument("--yolov5-dir", default="")
    parser.add_argument("--device", default="", help="Torch device, e.g. '', 'cpu', 'cuda:0'")
    parser.add_argument("--sizes", nargs="+", type=int, default=[256, 512])
    parser.add_argument("--std-threshold", type=float, default=10.0)
    parser.add_argument("--det-conf", type=float, default=0.3)
    parser.add_argument("--max-per-size", type=int, default=500)
    return parser.parse_args()


def iter_images(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in VALID_EXTS:
            yield path


def maybe_load_model(weights: str, yolov5_dir: str, device: str):
    if not weights:
        return None
    if yolov5_dir:
        model = torch.hub.load(yolov5_dir, "custom", path=weights, source="local")
    else:
        model = torch.hub.load("ultralytics/yolov5", "custom", path=weights)
    resolved_device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")
    model.to(resolved_device)
    if resolved_device != "cpu" and torch.cuda.is_available():
        model.half()
    return model


def has_detection(model, patch_bgr: np.ndarray, conf_thres: float) -> bool:
    if model is None:
        return False
    with torch.no_grad():
        results = model([cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2RGB)], size=patch_bgr.shape[0])
    det = results.xyxy[0]
    if det is None or det.shape[0] == 0:
        return False
    scores = det[:, 4].detach().cpu().numpy()
    return bool((scores >= conf_thres).any())


def main():
    args = parse_args()
    input_root = Path(args.input_root).resolve()
    output_root = Path(args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    model = maybe_load_model(args.weights, args.yolov5_dir, args.device)

    saved_counts = {size: 0 for size in args.sizes}
    meta: List[Dict[str, object]] = []

    for size in args.sizes:
        (output_root / str(size)).mkdir(parents=True, exist_ok=True)

    for image_path in iter_images(input_root):
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            continue
        image_h, image_w = image.shape[:2]
        for size in args.sizes:
            if saved_counts[size] >= args.max_per_size:
                continue
            stride = max(1, size // 2)
            for y in range(0, max(1, image_h - size + 1), stride):
                for x in range(0, max(1, image_w - size + 1), stride):
                    if saved_counts[size] >= args.max_per_size:
                        break
                    patch = image[y:y + size, x:x + size]
                    if patch.shape[0] != size or patch.shape[1] != size:
                        continue
                    stats = image_stats(patch)
                    if stats["std"] < args.std_threshold:
                        continue
                    if has_detection(model, patch, args.det_conf):
                        continue
                    saved_counts[size] += 1
                    out_path = output_root / str(size) / f"{saved_counts[size]:06d}.png"
                    cv2.imwrite(str(out_path), patch)
                    meta.append(
                        {
                            "path": str(out_path),
                            "src_img": str(image_path),
                            "size": size,
                            "x": x,
                            "y": y,
                            "stats": stats,
                        }
                    )
                if saved_counts[size] >= args.max_per_size:
                    break

    summary = {
        "input_root": str(input_root),
        "output_root": str(output_root),
        "saved_counts": saved_counts,
        "weights": args.weights,
    }
    (output_root / "_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_root / "_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
