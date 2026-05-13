#!/usr/bin/env python3
"""Backfill drug_class fields into entries based on drug_inn."""
import json
from pathlib import Path

DRUG_CLASS_MAP = {
    # Penicillins
    "amoxicillin": "Penicillin",
    "ampicillin": "Penicillin",
    "penicillin": "Penicillin",
    "piperacillin": "Penicillin",
    "flucloxacillin": "Penicillin",
    "co-amoxiclav": "Penicillin",
    "amoxicillin-clavulanate": "Penicillin",
    "amoxicillin/clavulanate": "Penicillin",
    "amoxicillin-clavulanic acid": "Penicillin",
    # Cephalosporins
    "cefuroxime": "Cephalosporin",
    "ceftriaxone": "Cephalosporin",
    "cefotaxime": "Cephalosporin",
    "ceftazidime": "Cephalosporin",
    "cefepime": "Cephalosporin",
    "cefoxitin": "Cephalosporin",
    # Carbapenems
    "meropenem": "Carbapenem",
    "imipenem": "Carbapenem",
    "ertapenem": "Carbapenem",
    "doripenem": "Carbapenem",
    # Fluoroquinolones
    "ciprofloxacin": "Fluoroquinolone",
    "levofloxacin": "Fluoroquinolone",
    "moxifloxacin": "Fluoroquinolone",
    "ofloxacin": "Fluoroquinolone",
    # Macrolides
    "azithromycin": "Macrolide",
    "clarithromycin": "Macrolide",
    "erythromycin": "Macrolide",
    # Aminoglycosides
    "gentamicin": "Aminoglycoside",
    "amikacin": "Aminoglycoside",
    "tobramycin": "Aminoglycoside",
    "streptomycin": "Aminoglycoside",
    # Glycopeptides
    "vancomycin": "Glycopeptide",
    "teicoplanin": "Glycopeptide",
    # Oxazolidinones
    "linezolid": "Oxazolidinone",
    # Lipopeptides
    "daptomycin": "Lipopeptide",
    # Tetracyclines
    "doxycycline": "Tetracycline",
    "tetracycline": "Tetracycline",
    "tigecycline": "Tetracycline",
    "minocycline": "Tetracycline",
    # Nitroimidazoles
    "metronidazole": "Nitroimidazole",
    # Lincosamides
    "clindamycin": "Lincosamide",
    # Monobactams
    "aztreonam": "Monobactam",
    # Polymyxins
    "colistin": "Polymyxin",
    "polymyxin b": "Polymyxin",
    # Fosfomycin
    "fosfomycin": "Fosfomycin",
    # Sulfonamides
    "co-trimoxazole": "Sulfonamide",
    "trimethoprim": "Sulfonamide",
    "trimethoprim-sulfamethoxazole": "Sulfonamide",
    # Others
    "chloramphenicol": "Phenicol",
    "rifampicin": "Rifamycin",
    "rifampin": "Rifamycin",
    "nitrofurantoin": "Nitrofuran",
}


def classify_drug(drug_inn):
    if not drug_inn:
        return None
    key = drug_inn.lower().strip()
    # Exact match
    if key in DRUG_CLASS_MAP:
        return DRUG_CLASS_MAP[key]
    # Try partial match for combinations
    for k, v in DRUG_CLASS_MAP.items():
        if k in key:
            return v
    return "Other"


def main():
    entries = []
    with open("data/entries_reviewed.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            entries.append(json.loads(line))
    
    updated = 0
    for e in entries:
        for rec in e.get("recommendations", {}).get("first_line", []):
            inn = rec.get("drug_inn")
            if inn and not rec.get("drug_class"):
                rec["drug_class"] = classify_drug(inn)
                if rec["drug_class"]:
                    updated += 1
        for rec in e.get("recommendations", {}).get("second_line", []):
            inn = rec.get("drug_inn")
            if inn and not rec.get("drug_class"):
                rec["drug_class"] = classify_drug(inn)
    
    with open("data/entries_reviewed.jsonl", "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    
    # Update SQLite
    import sqlite3
    conn = sqlite3.connect("data/kb.sqlite")
    conn.execute("DROP TABLE IF EXISTS entries")
    conn.execute("CREATE TABLE entries (entry_id TEXT PRIMARY KEY, data JSON)")
    for e in entries:
        conn.execute("INSERT INTO entries (entry_id, data) VALUES (?, ?)",
                     (e["entry_id"], json.dumps(e, ensure_ascii=False)))
    conn.commit()
    conn.close()
    
    print(f"Updated {updated} drug_class fields.")


if __name__ == "__main__":
    main()
