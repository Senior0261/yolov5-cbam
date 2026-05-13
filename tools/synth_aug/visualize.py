import argparse
from pathlib import Path

import cv2


VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images-dir", required=True)
    parser.add_argument("--labels-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--limit", type=int, default=50)
    return parser.parse_args()


def find_image(images_dir: Path, stem: str) -> Path:
    for ext in VALID_EXTS:
        path = images_dir / f"{stem}{ext}"
        if path.exists():
            return path
    raise FileNotFoundError(f"missing image for stem={stem}")


def draw_yolo_boxes(image, lines):
    height, width = image.shape[:2]
    for line in lines:
        parts = line.split()
        if len(parts) != 5:
            continue
        class_id = parts[0]
        xc, yc, ww, hh = map(float, parts[1:])
        box_w = ww * width
        box_h = hh * height
        center_x = xc * width
        center_y = yc * height
        x1 = int(round(center_x - box_w / 2))
        y1 = int(round(center_y - box_h / 2))
        x2 = int(round(center_x + box_w / 2))
        y2 = int(round(center_y + box_h / 2))
        cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 2)
        cv2.putText(image, str(class_id), (x1, max(0, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
    return image


def main():
    args = parse_args()
    images_dir = Path(args.images_dir).resolve()
    labels_dir = Path(args.labels_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    for index, label_path in enumerate(sorted(labels_dir.glob("*.txt"))):
        if index >= args.limit:
            break
        image_path = find_image(images_dir, label_path.stem)
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            continue
        lines = [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        image = draw_yolo_boxes(image, lines)
        cv2.imwrite(str(output_dir / f"{label_path.stem}.jpg"), image)


if __name__ == "__main__":
    main()
