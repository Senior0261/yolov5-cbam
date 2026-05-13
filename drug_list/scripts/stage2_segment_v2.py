#!/usr/bin/env python3
"""Stage 2 v2: Better segmentation with noise filtering and dedup."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone

# Target pathogens and their aliases for hint extraction
PATHOGEN_ALIASES = {
    "Klebsiella pneumoniae": ["Klebsiella pneumoniae", "K. pneumoniae", "Kpn"],
    "Escherichia coli": ["Escherichia coli", "E. coli"],
    "Staphylococcus aureus": ["Staphylococcus aureus", "S. aureus", "MRSA", "MSSA"],
    "Acinetobacter baumannii": ["Acinetobacter baumannii", "A. baumannii", "CRAB"],
    "Pseudomonas aeruginosa": ["Pseudomonas aeruginosa", "P. aeruginosa", "DTR-P. aeruginosa"],
    "Enterobacter aerogenes": ["Enterobacter aerogenes", "E. aerogenes"],
    "Achromobacter junii": ["Achromobacter junii", "A. junii"],
}

SITE_ALIASES = [
    "pneumonia", "lower respiratory tract", "LRTI",
    "CAP", "HAP", "VAP", "respiratory", "lung"
]

CONTEXT_ALIASES = [
    "ESBL", "CRE", "carbapenem-resistant", "MRSA", "MSSA", "VRE",
    "AmpC", "CRAB", "DTR", "susceptible", "resistant",
    "severe", "non-severe", "mild", "moderate",
    "adult", "pediatric", "children", "elderly", "pregnant",
    "first-line", "alternative", "empiric"
]

# Noise patterns to filter out (headers, footers, copyright, etc.)
NOISE_PATTERNS = [
    r"^©\s+.*All rights reserved",
    r"^Pneumonia: diagnosis and management \(NG250\)",
    r"^Subject to Notice of rights",
    r"^www\.nice\.org\.uk",
    r"^Page \d+ of \d+",
    r"^\d+$",  # standalone page number
    r"^The WHO AWaRe",
    r"^\d+\s+\|",  # TOC lines like "1 | Introduction"
    r"^Contents$",
    r"^Foreword$",
    r"^Acknowledgements$",
    r"^Acronyms and abbreviations$",
    r"^Glossary$",
    r"^References$",
    r"^Bibliography$",
    r"^Index$",
    r"^Appendix",
    r"^Using microbiology surveillance data",
    r"^All dosages are for normal renal function",
    r"^Treatment duration varies according to indication",
    r"^Other relevant WHO resources",
    r"^Coronavirus \(including SARS-CoV-2\)",
    r"^Why the committee made the recommendations",
    r"^How the recommendations might affect practice",
    r"^Full details of the evidence and the committee",
    r"^Recommendations for research",
    r"^Rationale and impact",
    r"^Terms used in this guideline",
    r"^Your responsibility",
    r"^General disclaimers",
    r"^Third-party materials",
    r"^Sales, rights and licensing",
    r"^Cataloguing-in-Publication",
    r"^Suggested citation",
    r"^Any mediation relating to disputes",
    r"^Under the terms of this licence",
    r"^ISBN \d",
    r"^Design and layout by",
]
NOISE_RE = re.compile("|".join(f"(?:{p})" for p in NOISE_PATTERNS), re.IGNORECASE)


def load_raw_md(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def get_chapter_text(md_text, page_start, page_end):
    """Extract text for a page range from markdown."""
    texts = []
    for p in range(page_start, page_end + 1):
        pattern = rf"<!-- page: {p} -->\n(.*?)\n(?=<!-- page: \d+ -->|$)"
        match = re.search(pattern, md_text, re.DOTALL)
        if match:
            texts.append(match.group(1).strip())
    return "\n\n".join(texts)


def is_noise(text):
    """Check if a text segment is noise (header/footer/copyright/etc)."""
    # Single-line short texts that are likely noise
    lines = text.strip().split("\n")
    if len(lines) == 1 and len(text) < 100:
        if NOISE_RE.search(text):
            return True
    # Multi-line but all match noise
    non_noise_lines = [l for l in lines if not NOISE_RE.search(l.strip())]
    if len(non_noise_lines) == 0:
        return True
    # Copyright blocks
    if "© NICE" in text or "© World Health Organization" in text:
        if len(text) < 300:
            return True
    # Stanford header
    if "Stanford Health Care Antimicrobial Dosing Reference Guide" in text and len(text) < 200:
        return True
    return False


def split_into_units(text, manual_id, chapter_id, page_start):
    """Split chapter text into atomic units."""
    units = []
    seq = 0
    
    # Split by double newlines, keeping tables intact
    segments = []
    current = []
    lines = text.split("\n")
    in_table = False
    
    for line in lines:
        if line.strip().startswith("|"):
            if current and not in_table:
                segments.append("\n".join(current))
                current = []
            in_table = True
            current.append(line)
        else:
            if in_table and line.strip() == "":
                segments.append("\n".join(current))
                current = []
                in_table = False
            elif in_table:
                current.append(line)
            else:
                if line.strip() == "":
                    if current:
                        segments.append("\n".join(current))
                        current = []
                else:
                    current.append(line)
    if current:
        segments.append("\n".join(current))
    
    for seg in segments:
        seg = seg.strip()
        if len(seg) < 30:
            continue
        if is_noise(seg):
            continue
        
        seq += 1
        unit_id = f"{manual_id}-{chapter_id}-U{seq:04d}"
        
        # Extract hints
        pathogen_hint = None
        for pathogen, aliases in PATHOGEN_ALIASES.items():
            for alias in aliases:
                if re.search(rf"\b{re.escape(alias)}\b", seg, re.IGNORECASE):
                    pathogen_hint = pathogen
                    break
            if pathogen_hint:
                break
        
        site_hint = None
        for alias in SITE_ALIASES:
            if re.search(rf"\b{re.escape(alias)}\b", seg, re.IGNORECASE):
                site_hint = alias
                break
        
        context_hint = None
        for alias in CONTEXT_ALIASES:
            if re.search(rf"\b{re.escape(alias)}\b", seg, re.IGNORECASE):
                context_hint = alias
                break
        
        units.append({
            "unit_id": unit_id,
            "raw_text": seg,
            "footnotes": [],
            "source_location": {
                "chapter_id": chapter_id,
                "page": page_start
            },
            "preliminary_tags": {
                "pathogen_hint": pathogen_hint,
                "site_hint": site_hint,
                "context_hint": context_hint
            }
        })
    
    return units


def main():
    configs = [
        ("who_aware", "source/who_aware_raw.md", "source/who_aware_chapter_index.json"),
        ("stanford_asp", "source/stanford_asp_raw.md", "source/stanford_asp_chapter_index.json"),
        ("nice_lrti", "source/nice_lrti_raw.md", "source/nice_lrti_chapter_index.json"),
    ]
    
    with open("source/chapters_filtered.json", "r", encoding="utf-8") as f:
        filtered = json.load(f)["filtered_chapters"]
    
    all_stats = {}
    
    for manual_id, md_path, _ in configs:
        print(f"Segmenting {manual_id}...")
        md_text = load_raw_md(md_path)
        chapters = [c for c in filtered if c["manual_id"] == manual_id]
        
        all_units = []
        for ch in chapters:
            ch_text = get_chapter_text(md_text, ch.get("page_start", 1), ch.get("page_end", ch.get("page_start", 1)))
            units = split_into_units(ch_text, manual_id, ch["chapter_id"], ch.get("page_start", 1))
            all_units.extend(units)
        
        # Deduplicate by raw_text
        seen = set()
        deduped = []
        for u in all_units:
            h = u["raw_text"]
            if h not in seen:
                seen.add(h)
                deduped.append(u)
        
        all_units = deduped
        
        # Sanity check
        needs_resegment = 0
        for u in all_units:
            l = len(u["raw_text"])
            if l < 30 or l > 1500:
                u["needs_resegment"] = True
                needs_resegment += 1
            else:
                u["needs_resegment"] = False
        
        out_file = f"source/{manual_id}_units.json"
        Path(out_file).write_text(json.dumps(all_units, indent=2, ensure_ascii=False), encoding="utf-8")
        
        total = len(all_units)
        err_rate = needs_resegment / total if total else 0
        all_stats[manual_id] = {"total_units": total, "needs_resegment": needs_resegment, "error_rate": round(err_rate, 3)}
        print(f"  Total units: {total}, needs_resegment: {needs_resegment} ({err_rate:.1%})")
        
        if err_rate > 0.1:
            print(f"  WARNING: error rate >10% for {manual_id}")
    
    # Write stage2_log
    log = {
        "stage": 2,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "stats": all_stats,
        "output_files": [f"source/{m}_units.json" for m, _, _ in configs]
    }
    Path("logs/stage2_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Stage 2 complete.")


if __name__ == "__main__":
    main()
