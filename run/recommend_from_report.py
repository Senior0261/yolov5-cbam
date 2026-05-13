
# -*- coding: utf-8 -*-
"""
Read YOLOv5 detection report (per-patch detections), compute bacteria proportions,
and, given a specimen type, join with specimen-specific drug recommendation tables
to produce a final recommendation report.

Inputs
------
--report_csv: Path to the CSV produced by your detection script (temp/results/report.csv)
--drug_dir:   Directory containing specimen-specific Excel files, e.g.
              recommendation_Specimen_Sputum.xlsx, recommendation_Specimen_Urine.xlsx, ...
--specimen:   Specimen type string (e.g., "Sputum", "Urine", "Secretion", "Phlegm", "Drainage fluid")
--out_dir:    Output directory (default: same folder as report)
--topn:       (optional) How many top antibiotics per (bacteria, recommendation level) to keep (default: keep all)

Assumptions about columns
-------------------------
Detection report CSV columns include:
    patch_filename, class_id, class_name, confidence, xmin, ymin, xmax, ymax
Only 'class_name' is required for proportion stats.

Specimen Excel files have (at least) columns (case-insensitive, flexible names handled):
    - Bacteria (细菌/菌种/细菌名称/...)
    - Antibiotic (抗生素/药物/...)
    - Recommendation (推荐度/推荐/建议/...)
    - SIR (SIR/敏感度/耐药等级/...; optional but supported)

Outputs
-------
- <out_dir>/final_recommendations.csv  : flattened table for each detected bacterium with antibiotic + recommendation (+ SIR if present)
- <out_dir>/summary.md                 : human-readable summary (per bacterium, sorted by recommendation degree), including proportions
- <out_dir>/detected_species.csv       : proportions table (bacteria, count, proportion%)

Author: AI CFU helper
"""
import argparse
import sys
from pathlib import Path
import re
import pandas as pd

# --- helpers -----------------------------------------------------------------

# Canonical 6-class mapping used in your model
CANONICAL_NAMES = {
    "eae": ["eae"],
    "aju": ["aju"],
    "kpn": ["kpn"],
    "aba": ["aba"],
    "ecoil": ["ecoil", "ecoli", "e_coli", "e. coli", "escherichia coli"],
    "sau": ["sau", "s. aureus", "staphylococcus aureus"],
}

def normalize_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())

def class_to_canonical(name: str) -> str:
    nm = normalize_text(name)
    for canon, aliases in CANONICAL_NAMES.items():
        for a in aliases:
            if normalize_text(a) == nm:
                return canon
    # no exact alias match: try loose contain
    for canon, aliases in CANONICAL_NAMES.items():
        for a in aliases:
            if normalize_text(a) in nm or nm in normalize_text(a):
                return canon
    return nm  # fall back

# Flexible column finder for recommendation Excel
COL_CANDIDATES = {
    "bacteria": ["bacteria", "细菌", "菌种", "细菌名称", "菌名", "germ", "organism"],
    "antibiotic": ["antibiotic", "抗生素", "药物", "drug", "药品"],
    "recommendation": ["recommendation", "推荐度", "推荐", "建议", "grade", "level", "recommend"],
    "sir": ["sir", "敏感度", "耐药等级", "s/i/r", "interpretation", "result"],
}

def find_column(df: pd.DataFrame, keys):
    cols = {normalize_text(c): c for c in df.columns}
    for k in keys:
        k_norm = normalize_text(k)
        # exact
        if k_norm in cols:
            return cols[k_norm]
        # loose contains
        for c_norm, orig in cols.items():
            if k_norm in c_norm:
                return orig
    return None

SPECIMEN_FILE_HINTS = [
    # (human_input_substring, excel_filename_contains_substring)
    ("sputum", "sputum"),
    ("urine", "urine"),
    ("secretion", "secretion"),
    ("phlegm", "phlegm"),
    ("drainage", "drainage"),
    ("drainage fluid", "drainage_fluid"),
    ("fluid", "fluid"),
]

def pick_specimen_file(drug_dir: Path, specimen: str) -> Path:
    files = list(drug_dir.glob("*.xlsx"))
    if not files:
        raise FileNotFoundError(f"No .xlsx files found under {drug_dir}")
    s_norm = normalize_text(specimen)
    # strong match by hint keywords in filename
    for key, hint in SPECIMEN_FILE_HINTS:
        if key in s_norm:
            for f in files:
                if hint in normalize_text(f.name):
                    return f
    # next: any filename containing specimen tokens
    tokens = [t for t in re.split(r"[\s_/\\\-]+", s_norm) if t]
    for f in files:
        name = normalize_text(f.name)
        if all(t in name for t in tokens):
            return f
    # fallback: if exactly one file, use it; else raise for explicitness
    if len(files) == 1:
        return files[0]
    raise FileNotFoundError(f"Could not decide specimen file from input='{specimen}'. Found files: {[f.name for f in files]}")

def load_recommendation_table(path: Path) -> pd.DataFrame:
    # read first sheet by default
    df = pd.read_excel(path)
    # map flexible columns
    col_bac = find_column(df, COL_CANDIDATES["bacteria"])
    col_ab  = find_column(df, COL_CANDIDATES["antibiotic"])
    col_rec = find_column(df, COL_CANDIDATES["recommendation"])
    col_sir = find_column(df, COL_CANDIDATES["sir"])
    needed = [col_bac, col_ab, col_rec]
    if any(c is None for c in needed):
        raise ValueError(f"Missing required columns in {path.name}. "
                         f"Detected -> Bacteria:{col_bac}, Antibiotic:{col_ab}, Recommendation:{col_rec}, SIR:{col_sir}")
    keep_cols = [col_bac, col_ab, col_rec] + ([col_sir] if col_sir else [])
    df = df[keep_cols].copy()
    df.columns = ["Bacteria", "Antibiotic", "Recommendation"] + (["SIR"] if col_sir else [])
    # normalize bacteria canonical name for join
    df["bacteria_key"] = df["Bacteria"].map(class_to_canonical)
    return df

# --- main pipeline ------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report_csv", required=True, help="Path to detection report.csv")
    ap.add_argument("--drug_dir", required=True, help="Directory of specimen-specific Excel files")
    ap.add_argument("--specimen", required=True, help="Specimen type, e.g. 'Sputum', 'Urine', 'Secretion', 'Phlegm', 'Drainage fluid'")
    ap.add_argument("--out_dir", default="", help="Output directory (default: report folder)")
    ap.add_argument("--topn", type=int, default=0, help="Top-N antibiotics per (bacterium,recommendation) to keep; 0=keep all")
    args = ap.parse_args()

    report_csv = Path(args.report_csv).resolve()
    drug_dir   = Path(args.drug_dir).resolve()
    out_dir    = Path(args.out_dir).resolve() if args.out_dir else report_csv.parent

    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) read detection report and compute proportions
    det = pd.read_csv(report_csv)
    if "class_name" not in det.columns:
        raise ValueError(f"'class_name' column not found in {report_csv}")
    det["bacteria_key"] = det["class_name"].map(class_to_canonical)
    counts = det["bacteria_key"].value_counts().rename_axis("bacteria_key").reset_index(name="count")
    total = counts["count"].sum()
    counts["proportion(%)"] = (counts["count"] / total * 100.0).round(2) if total > 0 else 0.0
    counts.to_csv(out_dir / "detected_species.csv", index=False)

    # 2) choose specimen file and load recommendation table
    specimen_file = pick_specimen_file(drug_dir, args.specimen)
    rec_df = load_recommendation_table(specimen_file)

    # 3) filter recommendations for detected species only
    detected_keys = set(counts["bacteria_key"].tolist())
    rec_filtered = rec_df[rec_df["bacteria_key"].isin(detected_keys)].copy()

    # Optional: order Recommendation levels (if present categories like Recommended/Not Recommended/Use with Caution)
    # We will try to impose a sensible order if strings are recognizable
    order_map = {
        "recommended": 0,
        "use with caution": 1,
        "caution": 1,
        "not recommended": 2,
        "禁用": 2,
        "不推荐": 2,
        "推荐": 0,
        "慎用": 1,
    }
    def rec_order(v):
        s = normalize_text(v)
        return order_map.get(s, 10)

    rec_filtered["rec_rank"] = rec_filtered["Recommendation"].map(rec_order)

    # 4) (optional) take top-N per bacterium per recommendation level
    if args.topn and args.topn > 0:
        rec_filtered = (rec_filtered
                        .sort_values(["bacteria_key", "rec_rank"] + (["SIR"] if "SIR" in rec_filtered.columns else []))
                        .groupby(["bacteria_key", "Recommendation"], as_index=False, group_keys=False)
                        .head(args.topn))

    # 5) assemble final table with proportions
    final = rec_filtered.merge(counts, on="bacteria_key", how="left")
    # Move/rename columns for clarity
    col_order = ["bacteria_key", "Bacteria", "proportion(%)", "Antibiotic", "Recommendation"]
    if "SIR" in final.columns:
        col_order.append("SIR")
    final = final[col_order]

    # 6) save outputs
    final_csv = out_dir / "final_recommendations.csv"
    final.to_csv(final_csv, index=False, encoding="utf-8-sig")

    # 7) write a readable summary.md
    md_lines = []
    md_lines.append(f"# Recommendation Summary for specimen: {args.specimen}\n")
    for _, row in counts.sort_values("proportion(%)", ascending=False).iterrows():
        bk = row["bacteria_key"]
        prop = row["proportion(%)"]
        md_lines.append(f"## Bacterium: {bk}  ({prop}%)\n")
        sub = final[final["bacteria_key"] == bk]
        if sub.empty:
            md_lines.append("_No recommendations found in the specimen table._\n")
            continue
        # group by Recommendation level for cleaner view
        for rec_level, sub2 in sub.groupby("Recommendation"):
            md_lines.append(f"**{rec_level}**")
            for _, r in sub2.iterrows():
                if "SIR" in sub2.columns:
                    md_lines.append(f"- {r['Antibiotic']} (SIR: {r['SIR']})")
                else:
                    md_lines.append(f"- {r['Antibiotic']}")
            md_lines.append("")  # blank line
        md_lines.append("")

    (out_dir / "summary.md").write_text("\n".join(md_lines), encoding="utf-8")

    print(f"[OK] Wrote outputs to: {out_dir}")
    print(f" - detected_species.csv")
    print(f" - final_recommendations.csv")
    print(f" - summary.md")

if __name__ == "__main__":
    main()
