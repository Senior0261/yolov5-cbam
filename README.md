# YOLOv5-CBAM CFU

Open-source-safe YOLOv5-CBAM code backup for CFU detection and downstream drug-candidate querying.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r drug_list/requirements.txt
```

## Core Entrypoints

- Detection training: `python train.py --cfg models/yolov5s_cbam.yaml --data data/finetune_v1/data.yaml --weights ''`
- Detection inference: `python detect.py --weights <weights.pt> --source <images_or_dir>`
- Detection validation: `python val.py --weights <weights.pt> --data data/finetune_v1/data.yaml`
- Drug candidate query: `python drug_list/scripts/query_kb.py`
- Detector-to-drug bridge demo:

```bash
python drug_list/scripts/link_detection_to_drug_candidates.py \
  --patient-summary drug_list/examples/patient_case_summary_template.csv \
  --output-dir /tmp/drug_candidates_demo
```

## Public Data Boundary

This backup intentionally includes source code, model YAMLs, public configuration templates, and non-sensitive derived knowledge-base artifacts. It excludes private training images, labels, raw patient tables, model weights, virtual environments, and local run outputs.

To train or validate YOLO, provide your own YOLO-format dataset and update `data/finetune_v1/data.yaml` so `train:` and `val:` point to accessible image lists or directories.

## Model Notes

`models/yolov5s_cbam.yaml` and `models/yolov5s_eca.yaml` are wired through:

- `models/attention.py`: `CBAM`, `ECA`
- `models/common.py`: `C3Attention`, `C3CBAM`, `C3ECA`
- `models/yolo.py`: parser registration for `C3Attention`, `C3CBAM`, `C3ECA`

TensorFlow export explicitly does not support these attention-augmented C3 modules yet.
