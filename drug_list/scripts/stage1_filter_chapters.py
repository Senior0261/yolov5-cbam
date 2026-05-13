#!/usr/bin/env python3
"""Stage 1 Step 1.3: Chapter filtering and Step 1.4 simplified QC."""
import json
import re
import random
from pathlib import Path
from datetime import datetime, timezone

# Keywords for filtering
KEYWORDS = [
    r"pneumonia", r"lower respiratory tract", r"LRTI",
    r"CAP", r"HAP", r"VAP",
    r"Klebsiella pneumoniae", r"K\. pneumoniae", r"Kpn",
    r"Escherichia coli", r"E\. coli",
    r"Staphylococcus aureus", r"S\. aureus",
    r"Acinetobacter baumannii", r"A\. baumannii",
    r"Pseudomonas aeruginosa", r"P\. aeruginosa",
    r"Enterobacter aerogenes", r"E\. aerogenes",
    r"Achromobacter junii", r"A\. junii",
    r"eae", r"aju",
    r"Enterobacterales", r"Staphylococcus", r"Acinetobacter",
    r"Pseudomonas", r"Enterobacter", r"Achromobacter",
    r"Klebsiella", r"Escherichia",
]
KEYWORD_RE = re.compile("|".join(KEYWORDS), re.IGNORECASE)


def load_chapter_index(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_raw_md(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def get_page_text(md_text, page_num):
    """Extract text for a specific page from markdown with page anchors."""
    pattern = rf"<!-- page: {page_num} -->\n(.*?)\n(?=<!-- page: \d+ -->|$)"
    match = re.search(pattern, md_text, re.DOTALL)
    return match.group(1).strip() if match else ""


def filter_chapters(index_path, md_path, manual_id):
    """Filter chapters that contain target keywords in title or body."""
    index = load_chapter_index(index_path)
    md_text = load_raw_md(md_path)
    chapters = index.get("chapters", [])
    
    filtered = []
    
    if not chapters:
        # No chapters detected (e.g., Stanford) - treat whole doc as one chapter
        if KEYWORD_RE.search(md_text):
            filtered.append({
                "chapter_id": f"{manual_id}-full_document",
                "title": f"{manual_id} full document",
                "level": 1,
                "page_start": 1,
                "page_end": len(md_text.split("<!-- page:")) - 1
            })
    else:
        for ch in chapters:
            # Check title
            if KEYWORD_RE.search(ch.get("title", "")):
                filtered.append(ch)
                continue
            # Check body text across pages
            body_match = False
            for p in range(ch.get("page_start", 1), ch.get("page_end", ch.get("page_start", 1)) + 1):
                page_text = get_page_text(md_text, p)
                if KEYWORD_RE.search(page_text):
                    body_match = True
                    break
            if body_match:
                filtered.append(ch)
    
    return filtered, index


def run_qc_sample(md_path, manual_id, sample_size=3):
    """Randomly sample pages for simplified QC."""
    md_text = load_raw_md(md_path)
    # Count total pages
    pages = re.findall(r"<!-- page: (\d+) -->", md_text)
    if not pages:
        return []
    total_pages = max(int(p) for p in pages)
    sample_pages = random.sample(range(1, total_pages + 1), min(sample_size, total_pages))
    
    results = []
    for p in sample_pages:
        text = get_page_text(md_text, p)
        # Simplified checks
        has_anchor = f"<!-- page: {p} -->" in md_text
        has_content = len(text.strip()) > 10
        # Table check - look for markdown table syntax
        has_table = "|" in text and "---" in text
        
        results.append({
            "page": p,
            "has_anchor": has_anchor,
            "has_content": has_content,
            "has_table": has_table,
            "char_count": len(text),
            "pass": has_anchor and has_content
        })
    
    return results


def main():
    configs = [
        ("source/who_aware_chapter_index.json", "source/who_aware_raw.md", "who_aware"),
        ("source/stanford_asp_chapter_index.json", "source/stanford_asp_raw.md", "stanford_asp"),
        ("source/nice_lrti_chapter_index.json", "source/nice_lrti_raw.md", "nice_lrti"),
    ]
    
    all_filtered = []
    qc_results = {}
    
    for idx_path, md_path, manual_id in configs:
        print(f"Filtering {manual_id}...")
        filtered, index = filter_chapters(idx_path, md_path, manual_id)
        
        for ch in filtered:
            ch["manual_id"] = manual_id
            ch["manual_year"] = index.get("manual_year")
            ch["sub_doc"] = index.get("sub_doc")
        
        all_filtered.extend(filtered)
        print(f"  {len(filtered)} chapters kept")
        
        # QC sample
        qc = run_qc_sample(md_path, manual_id)
        qc_results[manual_id] = qc
        all_pass = all(r["pass"] for r in qc)
        print(f"  QC sample: {len(qc)} pages, all_pass={all_pass}")
    
    # Write chapters_filtered.json
    chapters_filtered = {
        "filtered_chapters": all_filtered,
        "total_kept": len(all_filtered),
        "filter_keywords": KEYWORDS,
        "qc_sample": qc_results
    }
    Path("source/chapters_filtered.json").write_text(
        json.dumps(chapters_filtered, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    print(f"Wrote source/chapters_filtered.json ({len(all_filtered)} total chapters)")
    
    # Write stage1_log append
    log = {
        "stage": 1.3,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_filtered_chapters": len(all_filtered),
        "per_manual": {
            "who_aware": len([c for c in all_filtered if c["manual_id"] == "who_aware"]),
            "stanford_asp": len([c for c in all_filtered if c["manual_id"] == "stanford_asp"]),
            "nice_lrti": len([c for c in all_filtered if c["manual_id"] == "nice_lrti"]),
        },
        "qc_sample": qc_results
    }
    Path("logs/stage1_filter_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Done.")


if __name__ == "__main__":
    main()
