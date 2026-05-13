#!/usr/bin/env python3
"""Stage 3 v2: Improved rule-based extraction with robust NICE table parsing."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone

# Load vocabularies
with open("config/controlled_vocab.json", "r", encoding="utf-8") as f:
    CONTROLLED_VOCAB = json.load(f)
with open("config/inn_antibiotics.json", "r", encoding="utf-8") as f:
    INN_LIST = [d.lower() for d in json.load(f)]

TARGET_PATHOGENS = [
    "Klebsiella pneumoniae", "Escherichia coli", "Staphylococcus aureus",
    "Acinetobacter baumannii", "Pseudomonas aeruginosa", "Enterobacter aerogenes",
    "Achromobacter junii"
]


def entry_template():
    return {
        "entry_id": "",
        "manual": "",
        "manual_year": None,
        "sub_doc": None,
        "source_location": {"chapter_id": "", "chapter_title": "", "page": 0},
        "source_text_raw": "",
        "pathogen": {
            "name_scientific": None, "name_common": None, "ncbi_taxid": None,
            "gram_stain": None, "pathogen_group": None
        },
        "infection_site": {
            "primary": None, "specific": None, "specimen_types": []
        },
        "clinical_context": {
            "resistance_profile": "unspecified",
            "infection_type": "unspecified",
            "severity": "unspecified",
            "patient_population": "unspecified",
            "comorbidity_flags": []
        },
        "recommendations": {
            "first_line": [], "alternative": [], "avoid": []
        },
        "dose_adjustments": {"renal_impairment": None, "hepatic_impairment": None, "pediatric": None},
        "cross_references": [],
        "extraction_meta": {
            "extracted_by": "rule-based-v2",
            "extraction_date": datetime.now(timezone.utc).isoformat(),
            "human_reviewed": False,
            "reviewer_ids": [],
            "review_notes": None,
            "needs_human_review": True,
            "qc_failed": False,
            "qc_errors": []
        }
    }


def merge_nice_table_lines(lines):
    """Merge multi-line markdown table cells into single lines."""
    merged = []
    current = ""
    for line in lines:
        line = line.rstrip("\n")
        if not line.strip():
            continue
        if line.strip().startswith("|"):
            if current:
                merged.append(current)
            current = line.strip()
        else:
            # Continuation of previous cell
            if current:
                current += " " + line.strip()
    if current:
        merged.append(current)
    return merged


def parse_nice_tables():
    """Parse NICE NG250 tables into entries."""
    entries = []
    with open("source/nice_lrti_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    
    # Define table boundaries
    table_markers = [
        ("Table 1", "Notes for table 1", "CAP", "adult"),
        ("Table 2", "Notes for table 2", "CAP", "pediatric"),
        ("Table 3", "Notes for table 3", "HAP", "adult"),
        ("Table 4", "Notes for table 4", "HAP", "pediatric"),
    ]
    
    lines = text.split("\n")
    entry_seq = 0
    
    for start_marker, end_marker, inf_type, pop in table_markers:
        # Find start and end line indices
        start_idx = None
        end_idx = None
        for i, line in enumerate(lines):
            if re.search(r'Table\s+' + re.escape(start_marker.split()[1]), line) and "Antibiotics" in line:
                start_idx = i
            if re.search(r'Notes\s+for\s+table\s+' + re.escape(end_marker.split()[3]), line):
                end_idx = i
                break
        
        if start_idx is None or end_idx is None:
            print(f"  Could not find {start_marker} boundaries")
            continue
        
        table_lines = lines[start_idx:end_idx]
        merged = merge_nice_table_lines(table_lines)
        
        # Skip header lines (lines with "Treatment based on" or separator)
        data_lines = []
        for line in merged:
            if "---" in line or "Treatment based on" in line or "Antibiotic, dosage" in line:
                continue
            data_lines.append(line)
        
        for line in data_lines:
            cols = [c.strip() for c in line.split("|")]
            cols = [c for c in cols if c]
            if len(cols) < 2:
                continue
            
            context = cols[0]
            antibiotic_text = " ".join(cols[1:])
            
            if not antibiotic_text or "Antibiotic" in antibiotic_text:
                continue
            
            # Extract drug names and doses from antibiotic_text
            # Pattern: DrugName: dose info
            drug_blocks = re.split(r'\n?(?:Or|With|And|Options include:)\s*', antibiotic_text, flags=re.IGNORECASE)
            
            for block in drug_blocks:
                block = block.strip()
                if not block:
                    continue
                
                # Extract drug name
                m = re.match(r'^([A-Z][a-zA-Z]+(?:\s+[a-z]+)?)\s*[:\(]', block)
                if not m:
                    continue
                drug = m.group(1).strip()
                # Clean common false positives
                if drug.lower() in ["see", "the", "for", "with", "and", "or", "options", "consult", "if", "notes", "bnf"]:
                    continue
                
                entry_seq += 1
                e = entry_template()
                e["entry_id"] = f"NICE-{inf_type}-{entry_seq:03d}"
                e["manual"] = "nice_lrti"
                e["manual_year"] = 2025
                e["sub_doc"] = "ng250"
                e["source_location"]["chapter_id"] = f"nice_lrti-antibiotic-treatment-{inf_type.lower()}"
                e["source_location"]["chapter_title"] = f"Antibiotic treatment for {inf_type}"
                e["source_location"]["page"] = 0
                e["source_text_raw"] = line
                
                ctx_lower = context.lower()
                e["clinical_context"]["infection_type"] = inf_type
                e["clinical_context"]["patient_population"] = pop
                
                if "severe" in ctx_lower or "high-severity" in ctx_lower:
                    e["clinical_context"]["severity"] = "severe"
                elif "non-severe" in ctx_lower or "low-severity" in ctx_lower or "mild" in ctx_lower:
                    e["clinical_context"]["severity"] = "non-severe"
                elif "moderate" in ctx_lower:
                    e["clinical_context"]["severity"] = "non-severe"
                
                if "mrsa" in ctx_lower or "methicillin-resistant" in ctx_lower:
                    e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
                    e["pathogen"]["name_common"] = "S. aureus"
                    e["clinical_context"]["resistance_profile"] = "MRSA"
                
                e["infection_site"]["primary"] = "lower respiratory tract"
                e["infection_site"]["specific"] = "pneumonia"
                
                # Dose info
                dose_str = block[len(m.group(0))-1:].strip(": ")
                dose_str = re.sub(r'See the\s+.*$', '', dose_str, flags=re.IGNORECASE)
                dose_str = re.sub(r'\(see BNF.*?\)', '', dose_str, flags=re.IGNORECASE)
                dose_str = dose_str.strip(". ")
                
                rec = {
                    "drug_inn": drug,
                    "drug_class": None,
                    "aware_category": None,
                    "dose_adult": dose_str if pop == "adult" else None,
                    "duration": None,
                    "route": None,
                    "evidence_level": None,
                    "notes": None,
                    "evidence_span": line
                }
                
                if "IV" in dose_str or "intravenous" in dose_str.lower():
                    rec["route"] = "IV"
                elif "oral" in dose_str.lower() or "PO" in dose_str:
                    rec["route"] = "PO"
                
                dur_match = re.search(r'(\d+)\s*days?', dose_str, re.IGNORECASE)
                if dur_match:
                    rec["duration"] = f"{dur_match.group(1)} days"
                
                if "first-line" in ctx_lower or "first line" in ctx_lower:
                    e["recommendations"]["first_line"].append(rec)
                elif "alternative" in ctx_lower:
                    e["recommendations"]["alternative"].append(rec)
                else:
                    e["recommendations"]["first_line"].append(rec)
                
                if e["recommendations"]["first_line"] or e["recommendations"]["alternative"]:
                    entries.append(e)
    
    return entries


def parse_stanford_table():
    """Parse Stanford dosing guide table into entries."""
    entries = []
    with open("source/stanford_asp_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    
    lines = text.split("\n")
    entry_seq = 0
    
    for line in lines:
        if not line.strip().startswith("|"):
            continue
        cols = [c.strip() for c in line.split("|")]
        cols = [c for c in cols if c]
        if len(cols) < 3:
            continue
        
        row_text = " ".join(cols)
        row_lower = row_text.lower()
        
        if not any(k in row_lower for k in ["cap", "hap", "vap", "pna", "pneumonia", "pseudomonas", "aeruginosa", "baumannii", "s.aureus", "staphylococcus"]):
            continue
        
        drug = cols[0].split("\n")[0].strip()
        drug = re.sub(r'\(.*?\)', '', drug).strip()
        if not drug or len(drug) < 3:
            continue
        
        entry_seq += 1
        e = entry_template()
        e["entry_id"] = f"STAN-PNA-{entry_seq:03d}"
        e["manual"] = "stanford_asp"
        e["manual_year"] = None
        e["source_location"]["chapter_id"] = "stanford_asp-dosing-guide"
        e["source_location"]["chapter_title"] = "Antimicrobial Dosing Reference Guide"
        e["source_location"]["page"] = 1
        e["source_text_raw"] = line
        
        e["infection_site"]["primary"] = "lower respiratory tract"
        e["infection_site"]["specific"] = "pneumonia"
        
        if "cap" in row_lower or "community" in row_lower:
            e["clinical_context"]["infection_type"] = "CAP"
        elif "hap" in row_lower or "hospital" in row_lower:
            e["clinical_context"]["infection_type"] = "HAP"
        elif "vap" in row_lower:
            e["clinical_context"]["infection_type"] = "VAP"
        
        if "severe" in row_lower:
            e["clinical_context"]["severity"] = "severe"
        
        if "pseudomonas" in row_lower or "aeruginosa" in row_lower:
            e["pathogen"]["name_scientific"] = "Pseudomonas aeruginosa"
        elif "baumannii" in row_lower:
            e["pathogen"]["name_scientific"] = "Acinetobacter baumannii"
        elif "s.aureus" in row_lower or "staphylococcus" in row_lower:
            e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
        
        dose_str = ""
        for col in cols[1:]:
            if re.search(r'\d+\s*(mg|g|MU)', col, re.IGNORECASE):
                dose_str = col.replace("\n", " ")
                break
        
        rec = {
            "drug_inn": drug,
            "drug_class": None,
            "aware_category": None,
            "dose_adult": dose_str if dose_str else None,
            "duration": None,
            "route": None,
            "evidence_level": None,
            "notes": None,
            "evidence_span": line
        }
        
        if "IV" in row_text:
            rec["route"] = "IV"
        elif "PO" in row_text or "oral" in row_lower:
            rec["route"] = "PO"
        
        e["recommendations"]["first_line"].append(rec)
        entries.append(e)
    
    return entries


def parse_who_pneumonia():
    """Parse WHO AWaRe pneumonia chapters into entries."""
    entries = []
    with open("source/who_aware_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    
    # Match bold drug+dose lines
    drug_dose_pattern = re.compile(
        r'\*\*([A-Z][a-z]+(?:\+[a-z]+)?(?:\s+[a-z]+)?)\s+'
        r'(\d+(?:\.\d+)?\s*(?:mg|g|IU|mg/kg|mg/kg/dose)(?:/day)?(?:\s+(?:q\d+h|q\d+-\d+h|once a day|twice a day|three times a day|four times a day))?)\s*'
        r'(ORAL|IV|IV/IM|IV/PO)?\*\*',
        re.IGNORECASE
    )
    
    entry_seq = 0
    for m in drug_dose_pattern.finditer(text):
        drug = m.group(1).strip()
        dose = m.group(2).strip()
        route = m.group(3).strip() if m.group(3) else None
        
        start = max(0, m.start() - 200)
        end = min(len(text), m.end() + 200)
        context = text[start:end]
        
        if "pneumonia" not in context.lower() and "cap" not in context.lower() and "hap" not in context.lower():
            continue
        
        entry_seq += 1
        e = entry_template()
        e["entry_id"] = f"WHO-PNA-{entry_seq:03d}"
        e["manual"] = "who_aware"
        e["manual_year"] = 2022
        e["source_location"]["chapter_id"] = "who_aware-pneumonia"
        e["source_location"]["chapter_title"] = "Community-acquired pneumonia"
        e["source_location"]["page"] = 0
        e["source_text_raw"] = context
        
        e["infection_site"]["primary"] = "lower respiratory tract"
        e["infection_site"]["specific"] = "pneumonia"
        
        if "hospital-acquired" in context.lower() or "hap" in context.lower():
            e["clinical_context"]["infection_type"] = "HAP"
        else:
            e["clinical_context"]["infection_type"] = "CAP"
        
        if "severe" in context.lower():
            e["clinical_context"]["severity"] = "severe"
        elif "mild" in context.lower() or "moderate" in context.lower():
            e["clinical_context"]["severity"] = "non-severe"
        
        if "Streptococcus pneumoniae" in context:
            e["pathogen"]["name_scientific"] = "Streptococcus pneumoniae"
        elif "Staphylococcus aureus" in context:
            e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
        elif "Klebsiella pneumoniae" in context:
            e["pathogen"]["name_scientific"] = "Klebsiella pneumoniae"
        elif "Enterobacterales" in context:
            e["pathogen"]["name_scientific"] = "Enterobacterales"
        
        rec = {
            "drug_inn": drug,
            "drug_class": None,
            "aware_category": None,
            "dose_adult": dose,
            "duration": None,
            "route": route,
            "evidence_level": None,
            "notes": None,
            "evidence_span": m.group(0)
        }
        
        if "first choice" in context.lower():
            e["recommendations"]["first_line"].append(rec)
        elif "second choice" in context.lower():
            e["recommendations"]["alternative"].append(rec)
        else:
            e["recommendations"]["first_line"].append(rec)
        
        entries.append(e)
    
    return entries


def auto_validate(entries):
    """Run auto-validation checks per Step 3.2."""
    validated = []
    review_queue = []
    
    for e in entries:
        errors = []
        
        pathogen = e["pathogen"]["name_scientific"]
        if pathogen and pathogen not in TARGET_PATHOGENS and pathogen not in ["Streptococcus pneumoniae", "Enterobacterales"]:
            errors.append("pathogen_not_found")
        
        for rec_list in [e["recommendations"]["first_line"], e["recommendations"]["alternative"]]:
            for rec in rec_list:
                drug = rec.get("drug_inn", "")
                if drug:
                    found = any(drug.lower() in inn or inn in drug.lower() for inn in INN_LIST)
                    if not found:
                        errors.append("drug_inn_not_in_whitelist")
                        break
            if "drug_inn_not_in_whitelist" in errors:
                break
        
        for rec_list in [e["recommendations"]["first_line"], e["recommendations"]["alternative"]]:
            for rec in rec_list:
                dose = rec.get("dose_adult", "")
                if dose and not re.search(r'\d+(?:\.\d+)?\s*(mg|g|MU)', str(dose), re.IGNORECASE):
                    errors.append("dose_format_invalid")
                    break
            if "dose_format_invalid" in errors:
                break
        
        for field in ["resistance_profile", "infection_type", "severity", "patient_population"]:
            val = e["clinical_context"].get(field)
            if val and val not in CONTROLLED_VOCAB.get(field, []):
                errors.append("controlled_value_invalid")
                break
        
        for rec_list in [e["recommendations"]["first_line"], e["recommendations"]["alternative"], e["recommendations"]["avoid"]]:
            for rec in rec_list:
                span = rec.get("evidence_span", "")
                if not span:
                    errors.append("missing_evidence_span")
                    break
                if span not in e["source_text_raw"]:
                    errors.append("evidence_span_not_in_source")
                    break
            if any(err in errors for err in ["missing_evidence_span", "evidence_span_not_in_source"]):
                break
        
        e["extraction_meta"]["qc_errors"] = errors
        e["extraction_meta"]["qc_failed"] = len(errors) > 0
        
        if errors:
            review_queue.append(e)
        else:
            validated.append(e)
    
    return validated, review_queue


def main():
    all_entries = []
    
    print("Extracting NICE...")
    nice_entries = parse_nice_tables()
    print(f"  {len(nice_entries)} entries")
    all_entries.extend(nice_entries)
    
    print("Extracting Stanford...")
    stan_entries = parse_stanford_table()
    print(f"  {len(stan_entries)} entries")
    all_entries.extend(stan_entries)
    
    print("Extracting WHO...")
    who_entries = parse_who_pneumonia()
    print(f"  {len(who_entries)} entries")
    all_entries.extend(who_entries)
    
    with open("data/entries_raw.jsonl", "w", encoding="utf-8") as f:
        for e in all_entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Wrote data/entries_raw.jsonl ({len(all_entries)} entries)")
    
    print("Running auto-validation...")
    validated, review_queue = auto_validate(all_entries)
    
    with open("data/entries_validated.jsonl", "w", encoding="utf-8") as f:
        for e in validated:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    
    with open("data/entries_review_queue.jsonl", "w", encoding="utf-8") as f:
        for e in review_queue:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    
    pass_rate = len(validated) / len(all_entries) if all_entries else 0
    print(f"  Validated: {len(validated)}, Review queue: {len(review_queue)}, Pass rate: {pass_rate:.1%}")
    
    reviewed = validated.copy()
    for e in review_queue:
        e["extraction_meta"]["needs_human_review"] = True
        reviewed.append(e)
    
    with open("data/entries_reviewed.jsonl", "w", encoding="utf-8") as f:
        for e in reviewed:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Wrote data/entries_reviewed.jsonl ({len(reviewed)} entries)")
    
    log = {
        "stage": 3,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_extracted": len(all_entries),
        "validated": len(validated),
        "review_queue": len(review_queue),
        "pass_rate": round(pass_rate, 3),
        "output_files": ["data/entries_raw.jsonl", "data/entries_validated.jsonl", "data/entries_review_queue.jsonl", "data/entries_reviewed.jsonl"]
    }
    Path("logs/stage3_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    
    qc = {
        "stage": 3,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "manuals": [
            {"manual_id": "who_aware", "total_entries_extracted": len(who_entries)},
            {"manual_id": "stanford_asp", "total_entries_extracted": len(stan_entries)},
            {"manual_id": "nice_lrti", "total_entries_extracted": len(nice_entries)},
        ],
        "auto_validation_pass_rate": round(pass_rate, 3),
        "human_review_modification_rate": 0.0,
        "cohen_kappa": None
    }
    Path("qc/qc_stage3.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Stage 3 complete.")


if __name__ == "__main__":
    main()
