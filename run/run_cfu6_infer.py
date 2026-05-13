# -*- coding: utf-8 -*-
import os
import sys
import math
import csv
import argparse
from pathlib import Path
from typing import List, Tuple, Dict

import torch
import numpy as np
from PIL import Image

# ---------------------------
# 1) 配置与工具函数
# ---------------------------

CLASS_NAMES = {
    0: "eae",
    1: "aju",
    2: "kpn",
    3: "aba",
    4: "ecoil",
    5: "sau",
}

VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def find_images(root: Path) -> List[Path]:
    imgs = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in VALID_EXTS:
            imgs.append(p)
    return sorted(imgs)


def ensure_dir(p: Path):
    p.mkdir(parents=True, exist_ok=True)


def pad_to_1024_reflect(img: Image.Image) -> Image.Image:
    """
    将小图用『镜像填充』补到 1024×1024，避免黑边。
    对于 >=1024 的图像不会被调用（只用于整张图任一边 <1024 的情况）。
    """
    w, h = img.size
    tgt_w, tgt_h = 1024, 1024
    arr = np.array(img)
    if arr.ndim == 2:
        arr = arr[..., None]
    c = arr.shape[2]

    pad_w = max(0, tgt_w - w)
    pad_h = max(0, tgt_h - h)

    def reflect_pad(a, add_w, add_h):
        out = a
        if add_w > 0:
            ref_w = min(out.shape[1] - 1, add_w)
            right_block = np.fliplr(out[:, -ref_w:, :])
            while right_block.shape[1] < add_w:
                need = add_w - right_block.shape[1]
                chunk = np.fliplr(out[:, -min(out.shape[1] - 1, need):, :])
                right_block = np.concatenate([right_block, chunk], axis=1)
            out = np.concatenate([out, right_block[:, :add_w, :]], axis=1)
        if add_h > 0:
            ref_h = min(out.shape[0] - 1, add_h)
            bottom_block = np.flipud(out[-ref_h:, :, :])
            while bottom_block.shape[0] < add_h:
                need = add_h - bottom_block.shape[0]
                chunk = np.flipud(out[-min(out.shape[0] - 1, need):, :, :])
                bottom_block = np.concatenate([bottom_block, chunk], axis=0)
            out = np.concatenate([out, bottom_block[:add_h, :, :]], axis=0)
        return out

    out = reflect_pad(arr, pad_w, pad_h)
    if c == 1:
        out = out[:, :, 0]
        mode = "L"
    else:
        mode = "RGB"
    return Image.fromarray(out.astype(np.uint8), mode=mode)


def tile_to_1024(img: Image.Image) -> List[Tuple[Image.Image, Tuple[int, int]]]:
    """
    将任意尺寸图像按 1024 的步长平铺裁剪（顺序：左上→右下）。
    - 对于宽/高 >=1024：边缘 patch 通过“向内借位”把窗口挪回图内，保证 1024×1024 实像素。
    - 对于整张图某边 <1024：退化为 1 个 patch，使用镜像补齐到 1024×1024。
    返回: [(patch_img, (x0_adj, y0_adj)), ...]
    """
    w, h = img.size
    S = 1024

    # 小图：直接镜像补齐成一个 1024×1024 patch
    if w < S or h < S:
        patch = pad_to_1024_reflect(img)
        return [(patch, (0, 0))]

    # 大图：网格扫描（左上到右下），边缘“借位”确保窗口完整在图内
    nx = math.ceil(w / S)
    ny = math.ceil(h / S)

    patches = []
    visited = set()  # 防止边缘 clamp 后重复
    for iy in range(ny):
        for ix in range(nx):
            x0 = ix * S
            y0 = iy * S
            if x0 + S > w:
                x0 = w - S
            if y0 + S > h:
                y0 = h - S
            key = (x0, y0)
            if key in visited:
                continue
            visited.add(key)
            crop = img.crop((x0, y0, x0 + S, y0 + S))  # 1024×1024
            patches.append((crop, key))
    return patches


def load_yolov5_model(model_path: str, yolov5_dir: str = None):
    """
    兼容本地/远程两种加载方式。
    """
    if yolov5_dir and Path(yolov5_dir).exists():
        # 本地 repo
        model = torch.hub.load(yolov5_dir, 'custom', path=model_path, source='local')
    else:
        # 官方 hub（需要网络）
        model = torch.hub.load('ultralytics/yolov5', 'custom', path=model_path)
    return model


# ---------------------------
# 2) 主流程
# ---------------------------

def parse_args():
    parser = argparse.ArgumentParser(
        description="裁切(左上→右下)到 1024×1024，分批送入 YOLOv5(CFU-6) 检测，并生成报告。"
    )
    parser.add_argument("--input_dir", type=str, required=True, help="原始图像所在目录")
    parser.add_argument("--model_path", type=str, required=True, help="YOLOv5 模型路径（.pt）")
    parser.add_argument("--yolov5_dir", type=str, default=None, help="本地 yolov5 仓库路径（可选）")

    # 推理与后处理参数
    parser.add_argument("--imgsz", type=int, default=1024, help="推理输入尺寸（默认 1024）")
    parser.add_argument("--conf_thres", type=float, default=0.25, help="置信度阈值（默认 0.25）")
    parser.add_argument("--iou_thres", type=float, default=0.55, help="NMS IoU 阈值（默认 0.55）")
    parser.add_argument("--agnostic_nms", action="store_true", help="类别无关 NMS")
    parser.add_argument("--max_det", type=int, default=1000, help="单张最多检测数（默认 1000）")

    # 资源控制
    parser.add_argument("--batch", type=int, default=4, help="推理 batch size（默认 4）")
    parser.add_argument("--fp16", action="store_true", help="CUDA 上使用半精度推理")
    parser.add_argument("--device", type=str, default="", help="设备选择：'', 'cpu', '0', '0,1' 等；默认自动")

    return parser.parse_args()


def main():
    args = parse_args()

    input_dir = Path(args.input_dir).resolve()
    assert input_dir.exists(), f"输入目录不存在：{input_dir}"

    # 目录：输入/temp /results /images
    temp_dir = input_dir / "temp"
    crops_dir = temp_dir
    results_dir = temp_dir / "results"
    vis_images_dir = results_dir / "images"
    ensure_dir(crops_dir)
    ensure_dir(results_dir)
    ensure_dir(vis_images_dir)

    # 1) 搜图 & 裁切
    src_images = find_images(input_dir)
    if not src_images:
        print(f"[WARN] 在 {input_dir} 下未找到可用图像（支持的后缀：{sorted(VALID_EXTS)}）")
        sys.exit(0)

    print(f"[INFO] 共找到原始图像 {len(src_images)} 张，开始裁剪为 1024×1024（顺序：左上→右下）...")
    saved_patches: List[Path] = []
    for img_path in src_images:
        if temp_dir in img_path.parents:
            continue  # 跳过 temp 下补丁图
        try:
            img = Image.open(img_path).convert("RGB")
        except Exception as e:
            print(f"[WARN] 跳过无法读取的图像：{img_path}，原因：{e}")
            continue

        tiles = tile_to_1024(img)  # 已按顺序产生
        base = img_path.stem
        for idx, (tile, (x0, y0)) in enumerate(tiles):
            out_name = f"{base}_x{x0}_y{y0}.png"
            out_path = crops_dir / out_name
            tile.save(out_path)
            saved_patches.append(out_path)

    print(f"[INFO] 共生成 patch 图像 {len(saved_patches)} 张，保存在：{crops_dir}")

    # 2) 加载模型与设置参数
    print("[INFO] 正在加载 YOLOv5 模型...")
    model = load_yolov5_model(args.model_path, args.yolov5_dir)

    # 设备/半精度
    if args.device:
        model.to(args.device)
    use_cuda = torch.cuda.is_available() and (str(args.device).lower() != "cpu")
    if use_cuda and args.fp16:
        model.half()

    # 后处理参数（AutoShape 会读取这些属性）
    model.conf = float(args.conf_thres)
    model.iou = float(args.iou_thres)
    model.agnostic = bool(args.agnostic_nms)
    model.max_det = int(args.max_det)

    # 3) 分批推理 & 可视化保存
    print("[INFO] 开始对 patch 图像进行检测（分批）...")
    paths = [str(p) for p in saved_patches]
    bs = int(max(1, args.batch))

    all_files: List[str] = []
    all_xyxy = []

    with torch.no_grad():
        for i in range(0, len(paths), bs):
            batch_paths = paths[i:i + bs]
            results = model(batch_paths, size=int(args.imgsz))
            # 保存每批可视化到同一目录（会持续追加）
            results.save(save_dir=str(vis_images_dir))
            # 累积结果用于写 CSV
            all_files.extend(getattr(results, "files", []))
            all_xyxy.extend(results.xyxy)
            # 小卡可选清理显存碎片
            if use_cuda:
                torch.cuda.empty_cache()

    # 4) 写 CSV 报告
    report_csv = results_dir / "report.csv"
    per_class_counts: Dict[int, int] = {k: 0 for k in CLASS_NAMES.keys()}
    total_dets = 0

    files_order = [Path(f) for f in all_files]
    xyxy_list = all_xyxy

    with open(report_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "patch_filename", "class_id", "class_name", "confidence", "xmin", "ymin", "xmax", "ymax"
        ])
        for i, det in enumerate(xyxy_list):
            patch_file = files_order[i].name if i < len(files_order) else f"patch_{i}.png"
            if det is None or det.shape[0] == 0:
                continue
            det_np = det.detach().cpu().numpy()
            for row in det_np:
                xmin, ymin, xmax, ymax, conf, cls_id = row
                cls_id = int(cls_id)
                cls_name = CLASS_NAMES.get(cls_id, f"class_{cls_id}")
                writer.writerow([
                    patch_file, cls_id, cls_name,
                    f"{float(conf):.4f}",
                    f"{float(xmin):.1f}", f"{float(ymin):.1f}",
                    f"{float(xmax):.1f}", f"{float(ymax):.1f}",
                ])
                total_dets += 1
                per_class_counts[cls_id] = per_class_counts.get(cls_id, 0) + 1

        # SUMMARY
        writer.writerow([])
        writer.writerow(["SUMMARY"])
        writer.writerow(["total_detections", total_dets])
        detected_classes = [cid for cid, c in per_class_counts.items() if c > 0]
        writer.writerow(["detected_species_count", len(detected_classes)])
        writer.writerow(["detected_species_list",
                         ";".join([CLASS_NAMES.get(cid, str(cid)) for cid in detected_classes])])
        writer.writerow([])
        writer.writerow(["class_name", "count", "proportion(%)"])
        for cid in sorted(per_class_counts.keys()):
            c = per_class_counts[cid]
            prop = (c / total_dets * 100.0) if total_dets > 0 else 0.0
            writer.writerow([CLASS_NAMES.get(cid, str(cid)), c, f"{prop:.2f}"])

    print(f"[OK] 检测完成。")
    print(f" - Patch 输出目录：{crops_dir}")
    print(f" - 可视化检测图：{vis_images_dir}")
    print(f" - 报告文件：{report_csv}")


if __name__ == "__main__":
    """
    示例（PowerShell）：
    (yolov5) PS F:\Algorithm\yolov5-cfu\CFU\main> python run_cfu6_infer.py ^
      --input_dir "F:\Algorithm\yolov5-cfu\CFU\test\kpn+ecoil" ^
      --model_path "F:\Algorithm\yolov5-cfu\CFU\weights\cbam\best.pt" ^
      --yolov5_dir "F:\Algorithm\yolov5-cfu" ^
      --imgsz 1024 ^
      --conf_thres 0.30 ^
      --iou_thres 0.55 ^
      --agnostic_nms ^
      --max_det 1000 ^
      --batch 4 ^
      --fp16 ^
      --device 0
    """
    main()