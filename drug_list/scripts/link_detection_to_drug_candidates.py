#!/usr/bin/env python3
"""
Bridge YOLO patient Top-2 diagnosis output to the drug-list knowledge base.

Input:
  a detector patient-summary CSV

Output:
  JSON/CSV/Markdown summaries with Section A guideline drugs and Section B
  local AST candidates for each Top-1/Top-2 predicted pathogen.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DRUG_LIST_ROOT = SCRIPT_DIR.parent
REPO_ROOT = DRUG_LIST_ROOT.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from query_kb import query_kb


CLASS_TO_PATHOGEN = {
    "eae": "Enterobacter aerogenes",
    "aju": "Acinetobacter junii",
    "kpn": "Klebsiella pneumoniae",
    "aba": "Acinetobacter baumannii",
    "ecoil": "Escherichia coli",
    "sau": "Staphylococcus aureus",
    "pao": "Pseudomonas aeruginosa",
    "sal": "Salmonella enterica",
    "ste": "Streptococcus pneumoniae",
}
DRUG_NAME_DENYLIST = {"case", "cases", "single", "lower", "higher"}


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, fieldnames, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def parse_ranked_predictions(value):
    out = {}
    for part in (value or "").split("|"):
        if not part or ":" not in part:
            continue
        name, count = part.split(":", 1)
        try:
            out[name] = int(float(count))
        except ValueError:
            out[name] = 0
    return out


def compact_guideline_drugs(guideline_drugs, limit):
    compact = []
    for item in guideline_drugs:
        drug = item.get("drug_inn")
        if not drug or drug.strip().lower() in DRUG_NAME_DENYLIST:
            continue
        compact.append({
            "drug_inn": drug,
            "drug_class": item.get("drug_class"),
            "line_type": item.get("line_type", []),
            "sources": item.get("sources", []),
            "routes": item.get("routes", []),
            "durations": item.get("durations", []),
            "doses": item.get("doses", [])[:2],
            "agreement_count": item.get("agreement_count", 0),
            "conflict_count": item.get("conflict_count", 0),
        })
        if len(compact) >= limit:
            break
    return compact


def compact_ast_entries(ast_entries, limit):
    compact = []
    for entry in ast_entries[:limit]:
        candidate = (entry.get("candidate_drugs") or [{}])[0]
        compact.append({
            "entry_id": entry.get("entry_id"),
            "drug_inn": candidate.get("drug_inn"),
            "n_total": candidate.get("n_total"),
            "n_susceptible": candidate.get("n_susceptible"),
            "sensitivity_rate": candidate.get("sensitivity_rate"),
            "raw_sir_distribution": candidate.get("raw_sir_distribution"),
            "confidence_flag": "LOW_CONFIDENCE" if (candidate.get("n_total") or 0) < 10 else "",
            "not_clinically_reviewed": entry.get("extraction_meta", {}).get("not_clinically_reviewed", True),
            "guideline_xrefs": entry.get("cross_reference_to_guideline", [])[:3],
        })
    return compact


def build_case_result(row, args):
    ranked_counts = parse_ranked_predictions(row.get("ranked_predictions"))
    total_top_counts = sum(ranked_counts.values()) or int(row.get("num_detections") or 0) or 1
    predictions = []
    seen = set()
    for rank, class_name in enumerate([row.get("top1_pred"), row.get("top2_pred")], 1):
        if not class_name or class_name == "__background__" or class_name in seen:
            continue
        seen.add(class_name)
        pathogen = CLASS_TO_PATHOGEN.get(class_name)
        count = ranked_counts.get(class_name, 0)
        pred = {
            "rank": rank,
            "class_name": class_name,
            "pathogen": pathogen,
            "detection_count": count,
            "detection_fraction": count / total_top_counts if total_top_counts else 0.0,
            "match_level": "unsupported_class",
            "guideline_drugs": [],
            "ast_candidates": [],
            "warnings": [],
        }
        if not pathogen:
            pred["warnings"].append("No class-to-pathogen mapping configured.")
            predictions.append(pred)
            continue
        level, guideline_entries, _ast_entries_contextual, guideline_drugs = query_kb(
            pathogen_input=pathogen,
            site=args.site,
            infection_type=args.infection_type,
            resistance=args.resistance,
            severity=args.severity,
            db_path=args.db,
        )
        if level == "broad_match" and not args.include_broad_match:
            guideline_entries = []
            guideline_drugs = []
            pred["warnings"].append("Guideline broad_match suppressed because it is too nonspecific for physician-facing default output.")
        ast_level, _guideline_entries_ast, ast_entries, _guideline_drugs_ast = query_kb(
            pathogen_input=pathogen,
            site=args.site,
            db_path=args.db,
        )
        if ast_level == "broad_match" and not args.include_broad_match:
            ast_entries = []
            pred["warnings"].append("AST broad_match suppressed because it is too nonspecific for physician-facing default output.")
        pred["match_level"] = level
        pred["ast_match_level"] = ast_level
        pred["num_guideline_entries"] = len(guideline_entries)
        pred["num_ast_entries"] = len(ast_entries)
        pred["guideline_drugs"] = compact_guideline_drugs(guideline_drugs, args.max_guideline_drugs)
        pred["ast_candidates"] = compact_ast_entries(ast_entries, args.max_ast_candidates)
        if not pred["guideline_drugs"] and not pred["ast_candidates"]:
            pred["warnings"].append("No guideline or local AST candidate found for this query context.")
        if pred["ast_candidates"]:
            pred["warnings"].append("Local AST candidates are unvalidated and are not treatment recommendations.")
        predictions.append(pred)
    return {
        "case_key": row.get("case_key"),
        "case_id": row.get("case_id"),
        "diagnosis_dir": row.get("diagnosis_dir"),
        "num_images": int(row.get("num_images") or 0),
        "num_detections": int(row.get("num_detections") or 0),
        "detector_expected_targets": row.get("expected_targets", ""),
        "detector_untrained_context": row.get("untrained_context", ""),
        "top2_predictions": predictions,
    }


def write_markdown(path, payload):
    lines = [
        "# Detection-to-Drug Candidate Report",
        "",
        f"- Source: `{payload['source_patient_case_summary']}`",
        f"- Query context: site=`{payload['query_context']['site']}`, infection_type=`{payload['query_context']['infection_type']}`, resistance=`{payload['query_context']['resistance'] or ''}`",
        "- Section A is guideline-derived. Section B is local AST candidate space and is not clinically reviewed.",
        "",
    ]
    for case in payload["cases"]:
        lines.extend([
            f"## {case['case_key']}",
            "",
            f"- Detector Top2: {', '.join(p['class_name'] for p in case['top2_predictions'])}",
        ])
        for pred in case["top2_predictions"]:
            lines.append(f"- {pred['rank']}. `{pred['class_name']}` -> {pred['pathogen']} ({pred['match_level']})")
            if pred["guideline_drugs"]:
                drugs = ", ".join(d["drug_inn"] for d in pred["guideline_drugs"][:5] if d.get("drug_inn"))
                lines.append(f"  - Section A: {drugs}")
            if pred["ast_candidates"]:
                ast = ", ".join(
                    f"{d['drug_inn']} {100 * (d.get('sensitivity_rate') or 0):.1f}% ({d.get('n_susceptible')}/{d.get('n_total')})"
                    for d in pred["ast_candidates"][:5]
                    if d.get("drug_inn")
                )
                lines.append(f"  - Section B AST: {ast}")
            for warning in pred["warnings"]:
                lines.append(f"  - Warning: {warning}")
        lines.append("")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Link patient Top-2 detection output to drug candidate KB.")
    parser.add_argument("--patient-summary", required=True, help="patient_case_summary.csv from Plan D evaluation.")
    parser.add_argument("--output-dir", default=str(DRUG_LIST_ROOT / "outputs" / "detection_drug_candidates"))
    parser.add_argument("--db", default=str(DRUG_LIST_ROOT / "data" / "kb.sqlite"))
    parser.add_argument("--site", default="lower respiratory tract")
    parser.add_argument("--infection-type", default="HAP")
    parser.add_argument("--resistance", default=None)
    parser.add_argument("--severity", default=None)
    parser.add_argument("--max-guideline-drugs", type=int, default=8)
    parser.add_argument("--max-ast-candidates", type=int, default=8)
    parser.add_argument("--include-broad-match", action="store_true",
                        help="Include broad fallback matches. Default suppresses them as too nonspecific.")
    args = parser.parse_args()

    args.db = str(Path(args.db).resolve())
    rows = read_csv(args.patient_summary)
    cases = [build_case_result(row, args) for row in rows]
    payload = {
        "source_patient_case_summary": str(Path(args.patient_summary).resolve()),
        "query_context": {
            "site": args.site,
            "infection_type": args.infection_type,
            "resistance": args.resistance,
            "severity": args.severity,
        },
        "class_to_pathogen": CLASS_TO_PATHOGEN,
        "positioning": "Candidate drug space for physician selection; not an automated treatment recommendation.",
        "cases": cases,
    }

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "case_drug_candidates.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    flat_rows = []
    for case in cases:
        for pred in case["top2_predictions"]:
            flat_rows.append({
                "case_key": case["case_key"],
                "rank": pred["rank"],
                "class_name": pred["class_name"],
                "pathogen": pred["pathogen"],
                "match_level": pred["match_level"],
                "guideline_drugs": "|".join(d["drug_inn"] for d in pred["guideline_drugs"] if d.get("drug_inn")),
                "ast_candidates": "|".join(d["drug_inn"] for d in pred["ast_candidates"] if d.get("drug_inn")),
                "warnings": "|".join(pred["warnings"]),
            })
    write_csv(output_dir / "case_drug_candidates.csv", [
        "case_key", "rank", "class_name", "pathogen", "match_level", "guideline_drugs", "ast_candidates", "warnings"
    ], flat_rows)
    write_markdown(output_dir / "case_drug_candidates.md", payload)
    print(json.dumps({
        "cases": len(cases),
        "output_json": str(json_path),
        "output_csv": str(output_dir / "case_drug_candidates.csv"),
        "output_md": str(output_dir / "case_drug_candidates.md"),
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
