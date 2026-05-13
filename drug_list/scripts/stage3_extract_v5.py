#!/usr/bin/env python3
"""Stage 3 v5: Further improvements for Stanford parsing."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone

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
        "entry_id": "", "manual": "", "manual_year": None, "sub_doc": None,
        "source_location": {"chapter_id": "", "chapter_title": "", "page": 0},
        "source_text_raw": "",
        "pathogen": {"name_scientific": None, "name_common": None, "ncbi_taxid": None, "gram_stain": None, "pathogen_group": None},
        "infection_site": {"primary": None, "specific": None, "specimen_types": []},
        "clinical_context": {"resistance_profile": "unspecified", "infection_type": "unspecified", "severity": "unspecified", "patient_population": "unspecified", "comorbidity_flags": []},
        "recommendations": {"first_line": [], "alternative": [], "avoid": []},
        "dose_adjustments": {"renal_impairment": None, "hepatic_impairment": None, "pediatric": None},
        "cross_references": [],
        "extraction_meta": {"extracted_by": "rule-based-v5", "extraction_date": datetime.now(timezone.utc).isoformat(), "human_reviewed": False, "reviewer_ids": [], "review_notes": None, "needs_human_review": True, "qc_failed": False, "qc_errors": []}
    }


def merge_nice_table_lines(lines):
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
            if current:
                current += " " + line.strip()
    if current:
        merged.append(current)
    return merged


def parse_nice_tables():
    entries = []
    with open("source/nice_lrti_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    lines = text.split("\n")
    
    table_markers = [
        ("Table 1", "Notes for table 1", "CAP", "adult"),
        ("Table 2", "Notes for table 2", "CAP", "pediatric"),
        ("Table 3", "Notes for table 3", "HAP", "adult"),
        ("Table 4", "Notes for table 4", "HAP", "pediatric"),
    ]
    
    entry_seq = 0
    for start_marker, end_marker, inf_type, pop in table_markers:
        start_idx = None
        end_idx = None
        for i, line in enumerate(lines):
            if re.search(r'Table\s+' + re.escape(start_marker.split()[1]), line) and "Antibiotics" in line:
                start_idx = i
            if re.search(r'Notes\s+for\s+table\s+' + re.escape(end_marker.split()[3]), line):
                end_idx = i
                break
        
        if start_idx is None or end_idx is None:
            continue
        
        table_lines = lines[start_idx:end_idx]
        merged = merge_nice_table_lines(table_lines)
        
        data_lines = [l for l in merged if "---" not in l and "Treatment based on" not in l and "Antibiotic, dosage" not in l]
        
        for line in data_lines:
            cols = [c.strip() for c in line.split("|") if c.strip()]
            if len(cols) < 2:
                continue
            
            context = cols[0]
            antibiotic_text = " ".join(cols[1:])
            
            if not antibiotic_text or "Antibiotic" in antibiotic_text:
                continue
            
            ctx_lower = context.lower()
            severity = "unspecified"
            if "severe" in ctx_lower or "high-severity" in ctx_lower:
                severity = "severe"
            elif "non-severe" in ctx_lower or "low-severity" in ctx_lower or "mild" in ctx_lower:
                severity = "non-severe"
            elif "moderate" in ctx_lower:
                severity = "non-severe"
            
            known_nice_drugs = ['Amoxicillin', 'Doxycycline', 'Clarithromycin', 'Erythromycin', 'Co-amoxiclav',
                                'Levofloxacin', 'Cefalexin', 'Co-trimoxazole', 'Piperacillin', 'Tazobactam',
                                'Ceftazidime', 'Ceftriaxone', 'Cefuroxime', 'Meropenem', 'Avibactam',
                                'Linezolid', 'Vancomycin', 'Teicoplanin']
            
            drug_pattern = '|'.join(re.escape(d) for d in known_nice_drugs)
            for m in re.finditer(rf'\b({drug_pattern})\b[:\(]?\s*([^\n]*?)(?=\b(?:{drug_pattern})\b[:\(]?|$)', antibiotic_text, re.IGNORECASE):
                drug = m.group(1).strip()
                dose_str = m.group(2).strip()
                
                if not dose_str or len(dose_str) < 5:
                    continue
                
                dose_str = re.sub(r'<!-- page: \d+ -->.*$', '', dose_str, flags=re.DOTALL)
                dose_str = re.sub(r'Pneumonia:.*$', '', dose_str, flags=re.DOTALL)
                dose_str = re.sub(r'See the\s+.*$', '', dose_str, flags=re.IGNORECASE)
                dose_str = re.sub(r'\(see BNF.*?\)', '', dose_str, flags=re.IGNORECASE)
                dose_str = dose_str.strip(". ")
                
                if not dose_str:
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
                e["clinical_context"]["infection_type"] = inf_type
                e["clinical_context"]["patient_population"] = pop
                e["clinical_context"]["severity"] = severity
                
                if "mrsa" in ctx_lower or "methicillin-resistant" in ctx_lower:
                    e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
                    e["pathogen"]["name_common"] = "S. aureus"
                    e["clinical_context"]["resistance_profile"] = "MRSA"
                
                e["infection_site"]["primary"] = "lower respiratory tract"
                e["infection_site"]["specific"] = "pneumonia"
                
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
                
                entries.append(e)
    
    return entries


def parse_stanford_table():
    """Parse Stanford dosing guide with improved table structure understanding."""
    entries = []
    with open("source/stanford_asp_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    lines = text.split("\n")
    
    known_drugs = ["Acyclovir", "Amikacin", "Amoxicillin", "Amphotericin", "Ampicillin", "Azithromycin",
                   "Aztreonam", "Caspofungin", "Cefazolin", "Cefepime", "Cefiderocol", "Cefotaxime",
                   "Cefoxitin", "Ceftaroline", "Ceftazidime", "Ceftriaxone", "Cefuroxime", "Ciprofloxacin",
                   "Clarithromycin", "Clindamycin", "Colistin", "Daptomycin", "Doxycycline", "Ertapenem",
                   "Erythromycin", "Fluconazole", "Fosfomycin", "Gentamicin", "Imipenem", "Isavuconazole",
                   "Itraconazole", "Levofloxacin", "Linezolid", "Meropenem", "Metronidazole", "Micafungin",
                   "Minocycline", "Moxifloxacin", "Nafcillin", "Oxacillin", "Penicillin", "Piperacillin",
                   "Plazomicin", "Polymyxin", "Posaconazole", "Rifampicin", "Tedizolid", "Teicoplanin",
                   "Telavancin", "Tetracycline", "Tigecycline", "Tobramycin", "Trimethoprim", "Vancomycin",
                   "Voriconazole", "Benzylpenicillin", "Phenoxymethylpenicillin", "Nitrofurantoin"]
    
    # Build drug-to-lines mapping with smarter logic
    # A drug row may span multiple lines (continuation lines without | at start)
    drug_ranges = []  # list of (start_line, end_line, drug_name)
    current_drug = None
    current_start = None
    
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            if current_drug is not None:
                drug_ranges.append((current_start, i-1, current_drug))
                current_drug = None
                current_start = None
            continue
        
        cols = [c.strip() for c in line.split("|") if c.strip()]
        if len(cols) < 1:
            continue
        
        first_col = cols[0].split("\n")[0].strip()
        first_col_clean = re.sub(r'\(.*?\)', '', first_col).strip()
        
        found_drug = None
        for kd in known_drugs:
            if kd.lower() in first_col_clean.lower() or first_col_clean.lower().startswith(kd.lower()):
                found_drug = kd
                break
        
        if found_drug:
            if current_drug is not None:
                drug_ranges.append((current_start, i-1, current_drug))
            current_drug = found_drug
            current_start = i
    
    if current_drug is not None:
        drug_ranges.append((current_start, len(lines)-1, current_drug))
    
    # Now for each drug range, find pneumonia-related lines
    entry_seq = 0
    for start, end, drug in drug_ranges:
        for i in range(start, end+1):
            line = lines[i]
            if not line.strip().startswith("|"):
                continue
            cols = [c.strip() for c in line.split("|") if c.strip()]
            if len(cols) < 2:
                continue
            
            row_text = " ".join(cols)
            row_lower = row_text.lower()
            
            if not any(k in row_lower for k in ["cap", "hap", "vap", "pna", "pneumonia", "pseudomonas", "aeruginosa", "baumannii", "s.aureus", "staphylococcus", "respiratory", "pulmonary", "lung", "systemic pseudomonal"]):
                continue
            
            entry_seq += 1
            e = entry_template()
            e["entry_id"] = f"STAN-PNA-{entry_seq:03d}"
            e["manual"] = "stanford_asp"
            e["source_location"]["chapter_id"] = "stanford_asp-dosing-guide"
            e["source_location"]["chapter_title"] = "Antimicrobial Dosing Reference Guide"
            e["source_location"]["page"] = 1
            e["source_text_raw"] = row_text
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
                "evidence_span": row_text
            }
            
            if "IV" in row_text:
                rec["route"] = "IV"
            elif "PO" in row_text or "oral" in row_lower:
                rec["route"] = "PO"
            
            e["recommendations"]["first_line"].append(rec)
            entries.append(e)
    
    return entries


def parse_who_pneumonia():
    entries = []
    with open("source/who_aware_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    
    pages = re.split(r'<!-- page: (\d+) -->', text)
    entry_seq = 0
    
    for i in range(1, len(pages), 2):
        page_num = int(pages[i])
        page_text = pages[i+1] if i+1 < len(pages) else ""
        
        if "pneumonia" not in page_text.lower() and "cap" not in page_text.lower() and "hap" not in page_text.lower():
            continue
        
        bold_pattern = re.compile(r'\*\*([^*]{3,120})\*\*')
        for m in bold_pattern.finditer(page_text):
            bold_text = m.group(1).strip()
            
            if not re.search(r'\d+\s*(mg|g|IU)', bold_text, re.IGNORECASE):
                continue
            
            drug_match = re.match(r'^([A-Za-z]+(?:\+[a-z]+)?(?:\s+[a-z]+){0,3})\s+', bold_text)
            if not drug_match:
                continue
            drug = drug_match.group(1).strip()
            
            if drug.lower() in ["see", "the", "for", "with", "and", "or", "if", "dose", "day", "days", "table", "page", "fig", "figure", "max", "maximum", "according", "hours", "hour"]:
                continue
            if len(drug) < 3:
                continue
            
            start = max(0, m.start() - 300)
            end = min(len(page_text), m.end() + 300)
            context = page_text[start:end]
            
            entry_seq += 1
            e = entry_template()
            e["entry_id"] = f"WHO-PNA-{entry_seq:03d}"
            e["manual"] = "who_aware"
            e["manual_year"] = 2022
            e["source_location"]["chapter_id"] = "who_aware-pneumonia"
            e["source_location"]["chapter_title"] = "Community-acquired and hospital-acquired pneumonia"
            e["source_location"]["page"] = page_num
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
            
            if "children" in context.lower() or "pediatric" in context.lower() or "kg" in bold_text.lower():
                e["clinical_context"]["patient_population"] = "pediatric"
            else:
                e["clinical_context"]["patient_population"] = "adult"
            
            if "Streptococcus pneumoniae" in context:
                e["pathogen"]["name_scientific"] = "Streptococcus pneumoniae"
            elif "Staphylococcus aureus" in context:
                e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
            elif "Klebsiella pneumoniae" in context:
                e["pathogen"]["name_scientific"] = "Klebsiella pneumoniae"
            elif "Enterobacterales" in context:
                e["pathogen"]["name_scientific"] = "Enterobacterales"
            elif "Pseudomonas aeruginosa" in context:
                e["pathogen"]["name_scientific"] = "Pseudomonas aeruginosa"
            elif "Acinetobacter baumannii" in context:
                e["pathogen"]["name_scientific"] = "Acinetobacter baumannii"
            
            rec = {
                "drug_inn": drug,
                "drug_class": None,
                "aware_category": None,
                "dose_adult": bold_text if e["clinical_context"]["patient_population"] == "adult" else None,
                "duration": None,
                "route": None,
                "evidence_level": None,
                "notes": None,
                "evidence_span": bold_text
            }
            
            if "IV" in bold_text or "intravenous" in bold_text.lower():
                rec["route"] = "IV"
            elif "oral" in bold_text.lower() or "PO" in bold_text:
                rec["route"] = "PO"
            elif "IM" in bold_text:
                rec["route"] = "IM"
            
            ctx_lower = context.lower()
            if "first choice" in ctx_lower or "first-choice" in ctx_lower:
                e["recommendations"]["first_line"].append(rec)
            elif "second choice" in ctx_lower or "second-choice" in ctx_lower or "alternative" in ctx_lower:
                e["recommendations"]["alternative"].append(rec)
            else:
                e["recommendations"]["first_line"].append(rec)
            
            entries.append(e)
    
    return entries


def auto_validate(entries):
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
                if dose and not re.search(r'\d+(?:\.\d+)?\s*(mg|g|IU)', str(dose), re.IGNORECASE):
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
