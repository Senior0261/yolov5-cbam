#!/usr/bin/env python3
"""
Demo: Query the drug-list KB for a given pathogen / site / context.
Implements hierarchical fallback: exact match -> parent taxon -> syndromic.
"""
import json
import sqlite3
import re
from pathlib import Path
from collections import defaultdict, Counter

# Normalization helpers
SITES = {
    "lower_respiratory_tract": "lower respiratory tract",
    "upper_respiratory_tract": "upper respiratory tract",
    "urinary_tract": "urinary tract",
    "skin_and_soft_tissue": "skin and soft tissue",
    "central_nervous_system": "central nervous system",
    "intra_abdominal": "intra-abdominal",
    "bone_and_joint": "bone and joint",
    "cardiovascular_system": "cardiovascular system",
}

INFECTION_TYPES = {
    "hospital_acquired": "HAP",
    "community_acquired": "CAP",
    "hap": "HAP",
    "cap": "CAP",
}

RESISTANCE_PROFILES = {
    "esbl": "ESBL_positive",
    "esbl_positive": "ESBL_positive",
    "esbl+": "ESBL_positive",
    "esbl_producing": "ESBL_positive",
    "mrsa": "MRSA",
    "mssa": "MSSA",
    "cre": "CRE",
    "crab": "CRAB",
    "ampc": "AmpC",
    "vre": "VRE",
    "susceptible": "susceptible",
}


def normalize(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# Simple taxonomy fallback map: child -> parent
PATHOGEN_FALLBACK_RAW = {
    "klebsiella pneumoniae": "enterobacterales",
    "escherichia coli": "enterobacterales",
    "enterobacter aerogenes": "enterobacterales",
    "serratia marcescens": "enterobacterales",
    "proteus mirabilis": "enterobacterales",
    "acinetobacter baumannii": None,
    "acinetobacter junii": None,
    "pseudomonas aeruginosa": None,
    "staphylococcus aureus": None,
    "streptococcus pneumoniae": None,
}
# Build normalized-key lookup table
PATHOGEN_FALLBACK = {normalize(k): v for k, v in PATHOGEN_FALLBACK_RAW.items()}


def resolve_site(user_input):
    key = normalize(user_input)
    return SITES.get(key, user_input)


def resolve_infection_type(user_input):
    key = normalize(user_input)
    return INFECTION_TYPES.get(key, user_input)


def resolve_resistance(user_input):
    key = normalize(user_input)
    return RESISTANCE_PROFILES.get(key, user_input)


def query_sqlite(pathogen=None, site=None, resistance=None, infection_type=None, severity=None):
    """Query SQLite with optional fields; returns list of entry dicts."""
    conn = sqlite3.connect("data/kb.sqlite")
    
    conditions = []
    params = []
    
    if pathogen:
        conditions.append("(json_extract(data, '$.pathogen.name_scientific') = ?)")
        params.append(pathogen)
    if site:
        conditions.append("(json_extract(data, '$.infection_site.primary') = ?)")
        params.append(site)
    if resistance:
        conditions.append("(json_extract(data, '$.clinical_context.resistance_profile') = ?)")
        params.append(resistance)
    if infection_type:
        conditions.append("(json_extract(data, '$.clinical_context.infection_type') = ?)")
        params.append(infection_type)
    if severity:
        conditions.append("(json_extract(data, '$.clinical_context.severity') = ?)")
        params.append(severity)
    
    sql = "SELECT data FROM entries"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [json.loads(r[0]) for r in rows]


def rank_entries(entries, preferred_manuals=None):
    """Rank entries: prefer specialist guidelines > general; fewer review flags > more."""
    if preferred_manuals is None:
        preferred_manuals = ["who_aware", "nice_lrti", "stanford_asp"]
    
    def score(e):
        manual = e.get("manual", "")
        manual_score = -preferred_manuals.index(manual) if manual in preferred_manuals else -999
        review = 1 if e.get("extraction_meta", {}).get("needs_human_review") else 0
        has_xref = 1 if e.get("cross_references") else 0
        return (manual_score, -review, has_xref)
    
    return sorted(entries, key=score, reverse=True)


def merge_recommendations(entries):
    """Deduplicate and merge drug recommendations across entries (first_line + alternative)."""
    drugs = defaultdict(lambda: {
        "drug_inn": None,
        "drug_class": None,
        "doses": [],
        "routes": set(),
        "durations": set(),
        "sources": set(),
        "notes": set(),
        "line_type": set(),  # first_line / alternative
        "cross_refs": []
    })
    
    for e in entries:
        manual = e.get("manual", "")
        recs = e.get("recommendations", {})
        
        for line_type in ["first_line", "alternative"]:
            for rec in recs.get(line_type, []):
                inn = rec.get("drug_inn")
                if not inn:
                    continue
                # Clean up drug_inn (remove trailing artifacts like " d")
                inn = re.sub(r"\s+[a-z]$", "", inn.strip())
                key = normalize(inn)
                d = drugs[key]
                d["drug_inn"] = inn
                d["drug_class"] = rec.get("drug_class") or d["drug_class"]
                dose = rec.get("dose") or rec.get("dose_adult") or rec.get("evidence_span")
                if dose:
                    d["doses"].append(dose)
                if rec.get("route"):
                    d["routes"].add(rec["route"])
                if rec.get("duration"):
                    d["durations"].add(rec["duration"])
                d["sources"].add(manual)
                if rec.get("note") or rec.get("notes"):
                    d["notes"].add(rec.get("note") or rec.get("notes"))
                d["line_type"].add(line_type)
                d["cross_refs"].extend(e.get("cross_references", []))
    
    result = []
    for key, d in drugs.items():
        result.append({
            "drug_inn": d["drug_inn"],
            "drug_class": d["drug_class"],
            "doses": list(dict.fromkeys(d["doses"]))[:3],
            "routes": sorted(d["routes"]),
            "durations": sorted(d["durations"]),
            "sources": sorted(d["sources"]),
            "notes": sorted(d["notes"]),
            "line_type": sorted(d["line_type"]),
            "agreement_count": sum(1 for x in d["cross_refs"] if x.get("agreement")),
            "conflict_count": sum(1 for x in d["cross_refs"] if x.get("conflict_flag")),
        })
    
    # Sort: first_line preferred, then agreements, then fewer conflicts
    result.sort(key=lambda x: (
        "first_line" in x["line_type"],
        x["agreement_count"],
        -x["conflict_count"],
        len(x["sources"])
    ), reverse=True)
    return result


def query_kb(pathogen_input, site=None, resistance=None, infection_type=None, severity=None):
    """
    Main query function with hierarchical fallback.
    Returns (matched_level, entries, merged_drugs).
    """
    pathogen_norm = normalize(pathogen_input)
    site_resolved = resolve_site(site) if site else None
    it_resolved = resolve_infection_type(infection_type) if infection_type else None
    resistance_resolved = resolve_resistance(resistance) if resistance else None
    
    # Level 1: Exact pathogen match
    entries = query_sqlite(pathogen=pathogen_input, site=site_resolved, resistance=resistance_resolved,
                           infection_type=it_resolved, severity=severity)
    if entries:
        return "exact_pathogen", rank_entries(entries), merge_recommendations(entries)
    
    # Level 2: Parent taxon fallback
    parent = PATHOGEN_FALLBACK.get(pathogen_norm)
    if parent:
        parent_title = parent.capitalize()
        entries = query_sqlite(pathogen=parent_title, site=site_resolved, resistance=resistance_resolved,
                               infection_type=it_resolved, severity=severity)
        if entries:
            return f"parent_taxon({parent_title})", rank_entries(entries), merge_recommendations(entries)
    
    # Level 3: Syndromic / unspecified pathogen but matching site+context
    entries = query_sqlite(pathogen="unspecified", site=site_resolved, resistance=resistance_resolved,
                           infection_type=it_resolved, severity=severity)
    if entries:
        return "syndromic_empiric", rank_entries(entries), merge_recommendations(entries)
    
    # Level 4: Broadest match — any entry matching site or infection_type
    broad_entries = query_sqlite(site=site_resolved, infection_type=it_resolved)
    if broad_entries:
        return "broad_match", rank_entries(broad_entries), merge_recommendations(broad_entries)
    
    return "no_match", [], []


def print_results(level, entries, drugs, query_desc=""):
    print("=" * 75)
    print(f"QUERY RESULT  |  {query_desc}")
    print(f"Match level: {level}  |  Entries matched: {len(entries)}")
    print("=" * 75)
    
    if not drugs:
        print("No recommendations found.")
        return
    
    print(f"\n{'#':<4} {'Drug (INN)':<20} {'Class':<16} {'Line':<12} {'Sources':<18} {'A/C':<8}")
    print("-" * 75)
    for i, d in enumerate(drugs[:10], 1):
        src = ", ".join(d["sources"])
        line = "/".join(d["line_type"]) if d["line_type"] else "?"
        ac = f"{d['agreement_count']}/{d['conflict_count']}"
        print(f"{i:<4} {d['drug_inn']:<20} {d['drug_class'] or 'N/A':<16} {line:<12} {src:<18} {ac:<8}")
        if d["doses"]:
            for dose in d["doses"]:
                print(f"     └─ Dose: {dose[:80]}")
        if d["routes"]:
            print(f"     └─ Route: {', '.join(d['routes'])}")
        if d["durations"]:
            print(f"     └─ Duration: {', '.join(d['durations'])}")
        if d["notes"]:
            for note in d["notes"]:
                print(f"     └─ Note: {note[:80]}")
        print()
    
    print("-" * 75)
    print("SOURCE ENTRIES (top 5)")
    for e in entries[:5]:
        p = e.get("pathogen", {}).get("name_scientific") or "unspecified"
        site = e.get("infection_site", {}).get("primary") or "unspecified"
        ctx = e.get("clinical_context", {})
        resist = ctx.get("resistance_profile") or "unspecified"
        it = ctx.get("infection_type") or "unspecified"
        sev = ctx.get("severity") or "unspecified"
        pop = ctx.get("patient_population") or "unspecified"
        review = "[NEEDS REVIEW]" if e.get("extraction_meta", {}).get("needs_human_review") else ""
        drugs_in_entry = [r.get("drug_inn","") for r in e.get("recommendations",{}).get("first_line",[]) + e.get("recommendations",{}).get("alternative",[])]
        print(f"  {e['entry_id']:<14} | {e.get('manual'):<12} | {p:<22} | {site:<22} | {it}/{sev}/{pop} {review}")
        if drugs_in_entry:
            print(f"                 └─ Drugs: {', '.join(drugs_in_entry[:5])}")
    
    print("=" * 75)


def main():
    # Demo 1: Klebsiella pneumoniae + lower respiratory tract + HAP
    print("\n")
    print("DEMO 1: 患者检测为肺炎克雷伯菌 (Klebsiella pneumoniae) 感染")
    print("        感染部位: lower respiratory tract (HAP/VAP)")
    print("        感染类型: hospital_acquired (HAP)")
    print("\n")
    level, entries, drugs = query_kb(
        pathogen_input="Klebsiella pneumoniae",
        site="lower respiratory tract",
        infection_type="HAP"
    )
    print_results(level, entries, drugs, "K. pneumoniae | LRT | HAP")
    
    # Demo 2: Same but with ESBL resistance
    print("\n")
    print("DEMO 2: 肺炎克雷伯菌 + 产ESBL (ESBL-producing)")
    print("\n")
    level, entries, drugs = query_kb(
        pathogen_input="Klebsiella pneumoniae",
        site="lower respiratory tract",
        infection_type="HAP",
        resistance="ESBL"
    )
    print_results(level, entries, drugs, "K. pneumoniae | LRT | HAP | ESBL")
    
    # Demo 3: Pseudomonas aeruginosa (direct match exists)
    print("\n")
    print("DEMO 3: 铜绿假单胞菌 (Pseudomonas aeruginosa) 感染")
    print("\n")
    level, entries, drugs = query_kb(
        pathogen_input="Pseudomonas aeruginosa",
        site="lower respiratory tract",
        infection_type="HAP"
    )
    print_results(level, entries, drugs, "P. aeruginosa | LRT | HAP")
    
    # Demo 4: S. aureus + MRSA
    print("\n")
    print("DEMO 4: 金黄色葡萄球菌 + MRSA")
    print("\n")
    level, entries, drugs = query_kb(
        pathogen_input="Staphylococcus aureus",
        site="lower respiratory tract",
        infection_type="HAP",
        resistance="MRSA"
    )
    print_results(level, entries, drugs, "S. aureus | LRT | HAP | MRSA")


if __name__ == "__main__":
    main()
