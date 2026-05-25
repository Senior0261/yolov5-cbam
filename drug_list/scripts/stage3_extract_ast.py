#!/usr/bin/env python3
"""Stage 3 v1.2: Extract and aggregate a private AST source table."""
import json
import re
import csv
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict, Counter
import pandas as pd

# =============================================================================
# Mapping tables
# =============================================================================
PATHOGEN_MAP = {
    "鲍曼不动杆菌": "Acinetobacter baumannii",
    "铜绿假单胞菌": "Pseudomonas aeruginosa",
    "大肠埃希氏菌": "Escherichia coli",
    "肺炎克雷伯菌": "Klebsiella pneumoniae",
    "金黄色葡萄球菌": "Staphylococcus aureus",
    "肺炎链球菌": "Streptococcus pneumoniae",
    "琼氏不动杆菌": "Acinetobacter junii",
    "产气肠杆菌": "Enterobacter aerogenes",
    "霍氏肠杆菌": "Enterobacter hormaechei",
    "阴沟肠杆菌": "Enterobacter cloacae",
    "粘质沙雷氏菌": "Serratia marcescens",
    "皮特不动杆菌": "Acinetobacter pittii",
    "嗜麦芽窄食单胞菌": "Stenotrophomonas maltophilia",
    "屎肠球菌": "Enterococcus faecium",
    "奇异变形杆菌": "Proteus mirabilis",
    "纹带棒状杆菌": "Corynebacterium striatum",
    "产吲哚金黄杆菌": "Chryseobacterium indologenes",
    "蒙氏假单胞菌": "Pseudomonas monteilii",
}

DRUG_MAP = {
    "万古霉素": "Vancomycin",
    "两性霉素B": "Amphotericin B",
    "亚胺培南": "Imipenem",
    "他唑巴坦": "Tazobactam",
    "伊曲康唑": "Itraconazole",
    "伏立康唑": "Voriconazole",
    "克拉维酸": "Clavulanic acid",
    "克林霉素": "Clindamycin",
    "利奈唑胺": "Linezolid",
    "卡泊芬净": "Caspofungin",
    "厄他培南": "Ertapenem",
    "呋喃妥因": "Nitrofurantoin",
    "哌拉西林": "Piperacillin",
    "四环素": "Tetracycline",
    "复方磺胺": "Trimethoprim-sulfamethoxazole",
    "头孢他啶": "Ceftazidime",
    "头孢吡肟": "Cefepime",
    "头孢呋辛": "Cefuroxime",
    "头孢哌酮": "Cefoperazone",
    "头孢唑林": "Cefazolin",
    "头孢噻肟": "Cefotaxime",
    "头孢曲松": "Ceftriaxone",
    "头孢罗膦": "Ceftaroline",
    "头孢西丁": "Cefoxitin",
    "妥布霉素": "Tobramycin",
    "左氧氟沙星": "Levofloxacin",
    "庆大霉素": "Gentamicin",
    "替加环素": "Tigecycline",
    "替卡西林": "Ticarcillin",
    "替考拉宁": "Teicoplanin",
    "氟康唑": "Fluconazole",
    "氨曲南": "Aztreonam",
    "氨苄西林": "Ampicillin",
    "氯霉素": "Chloramphenicol",
    "泊沙康唑": "Posaconazole",
    "环丙沙星": "Ciprofloxacin",
    "米卡芬净": "Micafungin",
    "米诺环素": "Minocycline",
    "红霉素": "Erythromycin",
    "美罗培南": "Meropenem",
    "舒巴坦": "Sulbactam",
    "苯唑西林": "Oxacillin",
    "莫西沙星": "Moxifloxacin",
    "达托霉素": "Daptomycin",
    "链霉素": "Streptomycin",
    "阿米卡星": "Amikacin",
    "阿维巴坦": "Avibactam",
    "阿莫西林": "Amoxicillin",
    "青霉素": "Penicillin G",
    "黏菌素": "Colistin",
}

SPECIMEN_MAP = {
    "痰": "sputum",
    "痰 ": "sputum",
    "尿": "urine",
    "脓液": "pus",
    "分泌物": "secretion",
    "引流液": "drainage_fluid",
}

SPECIMEN_TO_SITE = {
    "sputum": "lower respiratory tract",
    "urine": "urinary tract",
    "pus": "skin and soft tissue",
    "secretion": "skin and soft tissue",
    "drainage_fluid": "intra-abdominal",
}

FUNGI = {"光滑念珠菌"}

SKIP_DRUGS = {
    "KB", "MIC", "五雪燕", "他唑巴坦MIC", "克拉维酸MIC",
    "庆大霉素筛选试验", "抗生素", "链霉素筛选试验",
    "氦苄西林", "氮苄西林", "敏感度"
}

SKIP_SENSITIVITY = {"WT", "NWT"}


# =============================================================================
# Helper functions
# =============================================================================
def normalize_sensitivity(raw):
    """Normalize a single sensitivity value."""
    val = str(raw).strip()
    if val in SKIP_SENSITIVITY:
        return "SKIP", None
    if val == "敏感度":
        return "SKIP", None
    if val == "SDD":
        return "SDD", None
    # Handle trailing-space "敏感 "
    if val.rstrip() == "敏感":
        return "S", None
    if val == "耐药":
        return "R", None
    if val == "中介":
        return "I", None
    # Handle numeric prefix + Chinese, e.g. "<=4 敏感", ">4 耐药"
    m = re.search(r'(敏感|耐药|中介|SDD)\s*$', val)
    if m:
        suffix = m.group(1)
        if suffix == "敏感":
            return "S", None
        elif suffix == "耐药":
            return "R", None
        elif suffix == "中介":
            return "I", None
        elif suffix == "SDD":
            return "SDD", None
    return None, val  # unparseable, return original for review


def is_merged_string(val):
    """Detect multi-token sensitivity strings like '敏感 敏感 敏感 ...'."""
    val = str(val).strip()
    tokens = val.split()
    if len(tokens) >= 3:
        # Check if tokens are mostly S/I/R/SDD keywords
        keywords = {"敏感", "耐药", "中介", "SDD"}
        keyword_count = sum(1 for t in tokens if t in keywords)
        if keyword_count >= 3:
            return True
    return False


def parse_sir_distribution(tokens):
    """Count S/I/R/SDD from a list of tokens."""
    dist = Counter()
    for t in tokens:
        if t == "敏感":
            dist["S"] += 1
        elif t == "耐药":
            dist["R"] += 1
        elif t == "中介":
            dist["I"] += 1
        elif t == "SDD":
            dist["SDD"] += 1
    return dict(dist)


def score_sir(dist):
    """Compute n_susceptible: S=1, I/SDD=0.5, R=0."""
    return (
        dist.get("S", 0) * 1.0
        + dist.get("I", 0) * 0.5
        + dist.get("SDD", 0) * 0.5
        + dist.get("R", 0) * 0.0
    )


# =============================================================================
# Main extraction
# =============================================================================
def main():
    print("Loading private AST source table...")
    df = pd.read_excel("PDF/private_ast_source.xlsx", sheet_name="merged")
    print(f"  Raw rows: {len(df)}")

    # Drop sir column (all NaN)
    if "sir" in df.columns:
        df = df.drop(columns=["sir"])

    # Track review-queue rows and unmapped drugs
    review_queue_rows = []
    unmapped_drugs = Counter()

    cleaned_rows = []
    skipped_reasons = Counter()

    for idx, row in df.iterrows():
        row_num = idx + 2  # Excel row number (1-based + header)

        # 1. Specimen type filter
        spec_raw = str(row.get("specimen_type", "")).strip()
        spec_raw_trimmed = spec_raw.rstrip()
        if spec_raw_trimmed not in SPECIMEN_MAP:
            skipped_reasons["specimen_not_in_whitelist"] += 1
            continue
        specimen = SPECIMEN_MAP[spec_raw_trimmed]

        # 2. Fungi filter
        bacteria_raw = str(row.get("bacteria", "")).strip()
        if bacteria_raw in FUNGI:
            skipped_reasons["fungus"] += 1
            continue

        # 3. Pathogen mapping
        if bacteria_raw not in PATHOGEN_MAP:
            skipped_reasons["pathogen_not_mapped"] += 1
            continue
        pathogen = PATHOGEN_MAP[bacteria_raw]

        # 4. Drug mapping
        drug_raw = str(row.get("antibiotic", "")).strip()
        if drug_raw in SKIP_DRUGS:
            skipped_reasons["drug_skip_list"] += 1
            continue
        if re.match(r'^[<=>]?\d', drug_raw) or re.match(r'^\d$', drug_raw):
            skipped_reasons["drug_numeric_artifact"] += 1
            continue
        if drug_raw not in DRUG_MAP:
            unmapped_drugs[drug_raw] += 1
            skipped_reasons["drug_unmapped"] += 1
            continue
        drug_inn = DRUG_MAP[drug_raw]

        # 5. Sensitivity parsing
        sens_raw = row.get("敏感度", "")
        if pd.isna(sens_raw):
            skipped_reasons["sensitivity_missing"] += 1
            continue

        # Check merged string
        if is_merged_string(sens_raw):
            tokens = str(sens_raw).strip().split()
            dist = parse_sir_distribution(tokens)
            if not dist:
                skipped_reasons["merged_no_tokens"] += 1
                continue
            review_queue_rows.append({
                "row_num": row_num,
                "patient_id": row.get("patient_id", ""),
                "bacteria": bacteria_raw,
                "antibiotic": drug_raw,
                "specimen_type": spec_raw,
                "sensitivity_raw": str(sens_raw).strip(),
                "sir_distribution": dist,
                "reason": "merged_sensitivity_string"
            })
            # Do NOT add to cleaned_rows for candidate_drugs
            continue

        # Single value
        norm, original = normalize_sensitivity(sens_raw)
        if norm == "SKIP":
            skipped_reasons["sensitivity_wt_nwt"] += 1
            continue
        if norm is None:
            # Unparseable single value
            review_queue_rows.append({
                "row_num": row_num,
                "patient_id": row.get("patient_id", ""),
                "bacteria": bacteria_raw,
                "antibiotic": drug_raw,
                "specimen_type": spec_raw,
                "sensitivity_raw": str(sens_raw).strip(),
                "sir_distribution": {},
                "reason": "unparseable_sensitivity"
            })
            skipped_reasons["sensitivity_unparseable"] += 1
            continue

        cleaned_rows.append({
            "row_num": row_num,
            "patient_id": row.get("patient_id", ""),
            "pathogen": pathogen,
            "drug_inn": drug_inn,
            "specimen": specimen,
            "sir": norm,
        })

    print(f"  Cleaned rows: {len(cleaned_rows)}")
    print(f"  Review queue rows: {len(review_queue_rows)}")
    print(f"  Skipped reasons: {dict(skipped_reasons)}")
    print(f"  Unmapped drugs: {len(unmapped_drugs)}")

    # =============================================================================
    # Aggregation by (pathogen, drug, specimen)
    # =============================================================================
    groups = defaultdict(lambda: {
        "row_nums": [],
        "patient_ids": set(),
        "sir_list": [],
    })

    for r in cleaned_rows:
        key = (r["pathogen"], r["drug_inn"], r["specimen"])
        g = groups[key]
        g["row_nums"].append(r["row_num"])
        g["patient_ids"].add(r["patient_id"])
        g["sir_list"].append(r["sir"])

    print(f"  Unique (pathogen, drug, specimen) groups: {len(groups)}")

    # =============================================================================
    # Load guideline entries for cross-reference linking
    # =============================================================================
    guideline_entries = []
    with open("data/entries_reviewed.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            if e.get("manual") != "local_ast":
                guideline_entries.append(e)
    print(f"  Guideline entries loaded: {len(guideline_entries)}")

    # Build (pathogen, drug) -> guideline entries lookup
    guideline_lookup = defaultdict(list)
    for e in guideline_entries:
        p = e.get("pathogen", {}).get("name_scientific")
        if not p:
            continue
        for rec in e.get("recommendations", {}).get("first_line", []):
            d = rec.get("drug_inn", "")
            if d:
                guideline_lookup[(p, d)].append((e["entry_id"], "first_line", rec))
        for rec in e.get("recommendations", {}).get("alternative", []):
            d = rec.get("drug_inn", "")
            if d:
                guideline_lookup[(p, d)].append((e["entry_id"], "alternative", rec))
        for rec in e.get("recommendations", {}).get("avoid", []):
            d = rec.get("drug_inn", "")
            if d:
                guideline_lookup[(p, d)].append((e["entry_id"], "avoid", rec))

    # =============================================================================
    # Build KB entries
    # =============================================================================
    ast_entries = []
    seq = 0
    for (pathogen, drug_inn, specimen), g in sorted(groups.items()):
        seq += 1
        sir_list = g["sir_list"]
        n_total = len(sir_list)
        dist = Counter(sir_list)
        n_susceptible = score_sir(dist)
        sensitivity_rate = round(n_susceptible / n_total, 3) if n_total > 0 else 0.0

        # Cross-reference to guideline
        cross_refs = []
        for entry_id, line_type, rec in guideline_lookup.get((pathogen, drug_inn), []):
            cross_refs.append({
                "guideline_entry_id": entry_id,
                "mentioned_as": line_type,
                "drug_inn": drug_inn,
                "evidence_span": rec.get("evidence_span", "")
            })

        entry = {
            "entry_id": f"AST-{seq:04d}",
            "manual": "local_ast",
            "manual_year": None,
            "sub_doc": None,
            "source_type": "private_ast",
            "source_location": {
                "file": "private_ast_source.xlsx",
                "rows": g["row_nums"]
            },
            "pathogen": {
                "name_scientific": pathogen,
                "name_common": None,
                "ncbi_taxid": None,
                "gram_stain": None,
                "pathogen_group": None
            },
            "infection_site": {
                "primary": SPECIMEN_TO_SITE.get(specimen, "unspecified"),
                "specific": None,
                "specimen_types": [specimen]
            },
            "clinical_context": {
                "resistance_profile": "unspecified",
                "infection_type": "unspecified",
                "severity": "unspecified",
                "patient_population": "adult",
                "comorbidity_flags": []
            },
            "candidate_drugs": [
                {
                    "drug_inn": drug_inn,
                    "n_total": n_total,
                    "n_susceptible": round(n_susceptible, 1),
                    "sensitivity_rate": sensitivity_rate,
                    "raw_sir_distribution": dict(dist)
                }
            ],
            "recommendations": {
                "first_line": [],
                "alternative": [],
                "avoid": []
            },
            "cross_references": [],
            "cross_reference_to_guideline": cross_refs,
            "extraction_meta": {
                "extracted_by": "rule-based-ast-aggregator",
                "extraction_date": datetime.now(timezone.utc).isoformat(),
                "human_reviewed": False,
                "reviewer_ids": [],
                "review_notes": "Real-world AST data; not a guideline recommendation.",
                "needs_human_review": False,
                "qc_failed": False,
                "qc_errors": [],
                "not_clinically_reviewed": True,
            },
            "disclaimer": "Real-world AST aggregation from local patients. Intended as candidate drug space, NOT treatment recommendation.",
            "needs_data_review": False,
        }
        ast_entries.append(entry)

    print(f"  AST entries generated: {len(ast_entries)}")

    # =============================================================================
    # Append to entries_reviewed.jsonl
    # =============================================================================
    existing_entries = []
    with open("data/entries_reviewed.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            existing_entries.append(json.loads(line))

    all_entries = existing_entries + ast_entries
    with open("data/entries_reviewed.jsonl", "w", encoding="utf-8") as f:
        for e in all_entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Wrote data/entries_reviewed.jsonl ({len(all_entries)} entries)")

    # =============================================================================
    # Write unmapped drugs CSV
    # =============================================================================
    Path("reports").mkdir(parents=True, exist_ok=True)
    with open("reports/cn_to_inn_unmapped.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["drug_cn", "count"])
        for drug, cnt in sorted(unmapped_drugs.items(), key=lambda x: -x[1]):
            writer.writerow([drug, cnt])
    print(f"Wrote reports/cn_to_inn_unmapped.csv ({len(unmapped_drugs)} unmapped)")

    # =============================================================================
    # Write review queue CSV
    # =============================================================================
    with open("reports/private_ast_review_queue.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["row_num", "patient_id", "bacteria", "antibiotic", "specimen_type",
                         "sensitivity_raw", "sir_distribution", "reason"])
        for r in review_queue_rows:
            writer.writerow([
                r["row_num"], r["patient_id"], r["bacteria"], r["antibiotic"],
                r["specimen_type"], r["sensitivity_raw"],
                json.dumps(r["sir_distribution"], ensure_ascii=False),
                r["reason"]
            ])
    print(f"Wrote reports/private_ast_review_queue.csv ({len(review_queue_rows)} rows)")

    # =============================================================================
    # Write drug map JSON
    # =============================================================================
    with open("scripts/cn_to_inn_map.json", "w", encoding="utf-8") as f:
        json.dump(DRUG_MAP, f, ensure_ascii=False, indent=2)
    print("Wrote scripts/cn_to_inn_map.json")

    # =============================================================================
    # Logs
    # =============================================================================
    log = {
        "stage": 3,
        "version": "1.2",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "local_ast",
        "raw_rows": len(df),
        "cleaned_rows": len(cleaned_rows),
        "review_queue_rows": len(review_queue_rows),
        "ast_entries": len(ast_entries),
        "unmapped_drugs": len(unmapped_drugs),
        "skipped_reasons": dict(skipped_reasons),
        "output_files": [
            "data/entries_reviewed.jsonl",
            "reports/cn_to_inn_unmapped.csv",
            "reports/private_ast_review_queue.csv",
            "scripts/cn_to_inn_map.json"
        ]
    }
    Path("logs/stage3_v1.2_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")

    print("Stage 3 v1.2 (AST extraction) complete.")


if __name__ == "__main__":
    main()
