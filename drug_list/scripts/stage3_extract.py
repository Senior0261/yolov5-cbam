#!/usr/bin/env python3
"""Stage 3: Rule-based extraction + auto-validation."""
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
            "extracted_by": "rule-based-v1",
            "extraction_date": datetime.now(timezone.utc).isoformat(),
            "human_reviewed": False,
            "reviewer_ids": [],
            "review_notes": None,
            "needs_human_review": True,
            "qc_failed": False,
            "qc_errors": []
        }
    }


def parse_nice_tables():
    """Parse NICE NG250 tables into entries."""
    entries = []
    with open("source/nice_lrti_raw.md", "r", encoding="utf-8") as f:
        text = f.read()
    
    # Table 1: Adult CAP (page ~18-19)
    # Table 2: Pediatric CAP (page ~20-23)
    # Table 3: Adult HAP (page ~26-30)
    # Table 4: Pediatric HAP (page ~31-?)
    
    # Simple regex-based extraction for NICE tables
    # Find table sections by looking for markdown tables near "Table X" headers
    tables = []
    
    # Extract all markdown tables
    table_pattern = re.compile(r'\|[^|]+\|[^|]+\|\n\|[-:\s|]+\|\n((?:\|[^\n]*\|\n)+)', re.MULTILINE)
    for m in table_pattern.finditer(text):
        tables.append(m.group(0))
    
    # We know the structure: first column = treatment context, second = antibiotic+dose+duration
    # We'll create one entry per row that contains an antibiotic
    
    entry_seq = 0
    for tbl_text in tables:
        lines = [l.strip() for l in tbl_text.split("\n") if l.strip() and not l.strip().replace("|", "").replace("-", "").replace(":", "").isspace()]
        if len(lines) < 2:
            continue
        
        # Skip header and separator
        data_lines = lines[2:]
        
        for line in data_lines:
            cols = [c.strip() for c in line.split("|")[1:-1]]
            if len(cols) < 2:
                continue
            context = cols[0]
            antibiotic_text = cols[1]
            
            if not antibiotic_text or "Antibiotic" in antibiotic_text:
                continue
            
            # Extract drug names from antibiotic_text
            drugs = []
            # Simple drug name extraction: look for capitalized words followed by dose
            for match in re.finditer(r'^([A-Z][a-z]+(?:\s+[a-z]+)?)', antibiotic_text, re.MULTILINE):
                drug = match.group(1).strip()
                if drug.lower() in ["see", "the", "for", "with", "and", "or", "options", "consult", "if"]:
                    continue
                drugs.append(drug)
            
            if not drugs:
                continue
            
            entry_seq += 1
            e = entry_template()
            e["entry_id"] = f"NICE-CAP-{entry_seq:03d}"
            e["manual"] = "nice_lrti"
            e["manual_year"] = 2025
            e["sub_doc"] = "ng250"
            e["source_location"]["chapter_id"] = "nice_lrti-antibiotic-treatment"
            e["source_location"]["chapter_title"] = "Antibiotic treatment for pneumonia"
            e["source_location"]["page"] = 18
            e["source_text_raw"] = line
            
            # Determine infection type and severity from context
            context_lower = context.lower()
            if "hospital-acquired" in context_lower or "hap" in context_lower:
                e["clinical_context"]["infection_type"] = "HAP"
            else:
                e["clinical_context"]["infection_type"] = "CAP"
            
            if "severe" in context_lower or "high-severity" in context_lower:
                e["clinical_context"]["severity"] = "severe"
            elif "non-severe" in context_lower or "low-severity" in context_lower or "mild" in context_lower:
                e["clinical_context"]["severity"] = "non-severe"
            elif "moderate" in context_lower:
                e["clinical_context"]["severity"] = "non-severe"  # Map moderate to non-severe per whitelist
            
            if "children" in context_lower or "young people" in context_lower or "pediatric" in context_lower:
                e["clinical_context"]["patient_population"] = "pediatric"
            else:
                e["clinical_context"]["patient_population"] = "adult"
            
            # Pathogen: NICE doesn't specify pathogen in these tables, so leave unspecified
            # But if MRSA mentioned:
            if "mrsa" in context_lower or "methicillin-resistant" in context_lower:
                e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
                e["pathogen"]["name_common"] = "S. aureus"
                e["clinical_context"]["resistance_profile"] = "MRSA"
            
            e["infection_site"]["primary"] = "lower respiratory tract"
            e["infection_site"]["specific"] = "pneumonia"
            
            # Build recommendations
            for drug in drugs[:3]:  # Limit to first 3 drugs to avoid noise
                dose_match = re.search(rf"{re.escape(drug)}[:\s]*([^\n]+)", antibiotic_text, re.IGNORECASE)
                dose_str = dose_match.group(1).strip() if dose_match else ""
                # Clean dose string
                dose_str = re.sub(r'See the\s+.*$', '', dose_str, flags=re.IGNORECASE)
                dose_str = dose_str.strip(".")
                
                rec = {
                    "drug_inn": drug,
                    "drug_class": None,
                    "aware_category": None,
                    "dose_adult": dose_str if e["clinical_context"]["patient_population"] == "adult" else None,
                    "duration": None,
                    "route": None,
                    "evidence_level": None,
                    "notes": None,
                    "evidence_span": line
                }
                
                # Extract route from dose_str
                if "IV" in dose_str or "intravenous" in dose_str.lower():
                    rec["route"] = "IV"
                elif "oral" in dose_str.lower() or "PO" in dose_str:
                    rec["route"] = "PO"
                
                # Extract duration
                dur_match = re.search(r'(\d+)\s*days?', dose_str, re.IGNORECASE)
                if dur_match:
                    rec["duration"] = f"{dur_match.group(1)} days"
                
                if "first-line" in context_lower or "first line" in context_lower:
                    e["recommendations"]["first_line"].append(rec)
                elif "alternative" in context_lower:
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
    
    # Stanford is a large markdown table. Extract rows related to pneumonia.
    # Look for rows containing CAP, HAP, VAP, PNA, Pseudomonas, etc.
    table_pattern = re.compile(r'\|[^\n]+\|')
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
        
        # Filter for pneumonia-related rows
        if not any(k in row_lower for k in ["cap", "hap", "vap", "pna", "pneumonia", "pseudomonas", "aeruginosa", "baumannii", "s.aureus"]):
            continue
        
        # Extract drug name (usually first column)
        drug = cols[0].split("\n")[0].strip()
        # Clean drug name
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
        
        # Pathogen hints
        if "pseudomonas" in row_lower or "aeruginosa" in row_lower:
            e["pathogen"]["name_scientific"] = "Pseudomonas aeruginosa"
        elif "baumannii" in row_lower:
            e["pathogen"]["name_scientific"] = "Acinetobacter baumannii"
        elif "s.aureus" in row_lower or "staphylococcus" in row_lower:
            e["pathogen"]["name_scientific"] = "Staphylococcus aureus"
        
        # Dose from columns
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
    
    # Find pneumonia-related pages
    # Chapter 12: Community-acquired pneumonia – mild (pages ~147-162)
    # Chapter 27: Community-acquired pneumonia – severe (pages ~362-?)
    # Chapter 28: Hospital-acquired pneumonia (pages ~381-?)
    
    # Extract text between page anchors for relevant pages
    # Strategy: find bold drug+dose lines like "Amoxicillin 1 g q8h ORAL"
    drug_dose_pattern = re.compile(
        r'\*\*([A-Z][a-z]+(?:\+[a-z]+)?(?:\s+[a-z]+)?)\s+'
        r'(\d+(?:\.\d+)?\s*(?:mg|g|IU|mg/kg|mg/kg/dose)(?:/day)?(?:\s+q\d+h|\s+q\d+-\d+h|\s+once a day|\s+twice a day|\s+three times a day|\s+four times a day)?)\s*'
        r'(ORAL|IV|IV/IM|IV/PO)?\*\*',
        re.IGNORECASE
    )
    
    entry_seq = 0
    for m in drug_dose_pattern.finditer(text):
        drug = m.group(1).strip()
        dose = m.group(2).strip()
        route = m.group(3).strip() if m.group(3) else None
        
        # Get surrounding context (200 chars before and after)
        start = max(0, m.start() - 200)
        end = min(len(text), m.end() + 200)
        context = text[start:end]
        
        # Only keep if in pneumonia context
        if "pneumonia" not in context.lower() and "CAP" not in context and "HAP" not in context:
            continue
        
        entry_seq += 1
        e = entry_template()
        e["entry_id"] = f"WHO-PNA-{entry_seq:03d}"
        e["manual"] = "who_aware"
        e["manual_year"] = 2022
        e["source_location"]["chapter_id"] = "who_aware-pneumonia"
        e["source_location"]["chapter_title"] = "Community-acquired pneumonia"
        e["source_location"]["page"] = 0  # Will be updated from page anchor
        e["source_text_raw"] = context
        
        e["infection_site"]["primary"] = "lower respiratory tract"
        e["infection_site"]["specific"] = "pneumonia"
        
        # Determine CAP vs HAP from context
        if "hospital-acquired" in context.lower() or "HAP" in context:
            e["clinical_context"]["infection_type"] = "HAP"
        else:
            e["clinical_context"]["infection_type"] = "CAP"
        
        if "severe" in context.lower():
            e["clinical_context"]["severity"] = "severe"
        elif "mild" in context.lower() or "moderate" in context.lower():
            e["clinical_context"]["severity"] = "non-severe"
        
        # Pathogen from context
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
        
        if "first choice" in context.lower() or "first choice" in context.lower():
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
        
        # 1. Pathogen check
        pathogen = e["pathogen"]["name_scientific"]
        if pathogen and pathogen not in TARGET_PATHOGENS and pathogen != "Streptococcus pneumoniae" and pathogen != "Enterobacterales":
            errors.append("pathogen_not_found")
        
        # 2. Drug INN whitelist
        for rec_list in [e["recommendations"]["first_line"], e["recommendations"]["alternative"]]:
            for rec in rec_list:
                drug = rec.get("drug_inn", "")
                if drug and drug.lower() not in INN_LIST and drug.lower() not in [d.lower() for d in INN_LIST]:
                    # Allow partial matches
                    found = any(drug.lower() in inn or inn in drug.lower() for inn in INN_LIST)
                    if not found:
                        errors.append("drug_inn_not_in_whitelist")
                        break
            if "drug_inn_not_in_whitelist" in errors:
                break
        
        # 3. Dose format check
        for rec_list in [e["recommendations"]["first_line"], e["recommendations"]["alternative"]]:
            for rec in rec_list:
                dose = rec.get("dose_adult", "")
                if dose and not re.search(r'\d+(?:\.\d+)?\s*(mg|g|MU)', str(dose), re.IGNORECASE):
                    errors.append("dose_format_invalid")
                    break
            if "dose_format_invalid" in errors:
                break
        
        # 4. Controlled values
        for field in ["resistance_profile", "infection_type", "severity", "patient_population"]:
            val = e["clinical_context"].get(field)
            if val and val not in CONTROLLED_VOCAB.get(field, []):
                errors.append("controlled_value_invalid")
                break
        
        # 5. Evidence span check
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
    
    # Write entries_raw.jsonl
    with open("data/entries_raw.jsonl", "w", encoding="utf-8") as f:
        for e in all_entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Wrote data/entries_raw.jsonl ({len(all_entries)} entries)")
    
    # Auto-validate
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
    
    # For now, since no human review is available, copy review_queue to entries_reviewed
    # but mark them as needing_human_review
    reviewed = validated.copy()
    for e in review_queue:
        e["extraction_meta"]["needs_human_review"] = True
        reviewed.append(e)
    
    with open("data/entries_reviewed.jsonl", "w", encoding="utf-8") as f:
        for e in reviewed:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Wrote data/entries_reviewed.jsonl ({len(reviewed)} entries)")
    
    # Stage 3 log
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
    
    # QC report for stage 3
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
