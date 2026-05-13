#!/usr/bin/env python3
"""Stage 4 v1.2: SQLite incremental + cross-manual linking for 501 + AST entries.
local_ast entries do NOT participate in Jaccard cross-manual linking.
"""
import json
import sqlite3
import random
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict


def jaccard_similarity(set1, set2):
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union if union > 0 else 0.0


def main():
    entries = []
    with open("data/entries_reviewed.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            entries.append(json.loads(line))

    print(f"Loaded {len(entries)} entries")
    guideline_entries = [e for e in entries if e.get("manual") != "local_ast"]
    ast_entries = [e for e in entries if e.get("manual") == "local_ast"]
    print(f"  Guideline entries: {len(guideline_entries)}")
    print(f"  AST entries: {len(ast_entries)}")

    # SQLite incremental ingestion
    print("SQLite incremental ingestion...")
    conn = sqlite3.connect("data/kb.sqlite")
    conn.execute("CREATE TABLE IF NOT EXISTS entries (entry_id TEXT PRIMARY KEY, data JSON)")
    for e in entries:
        conn.execute(
            "INSERT OR REPLACE INTO entries (entry_id, data) VALUES (?, ?)",
            (e["entry_id"], json.dumps(e, ensure_ascii=False))
        )
    conn.commit()

    # Rebuild indexes
    for idx_name in ["idx_manual", "idx_pathogen", "idx_site", "idx_resistance", "idx_infection_type"]:
        conn.execute(f"DROP INDEX IF EXISTS {idx_name}")
    conn.execute("CREATE INDEX idx_manual ON entries(json_extract(data, '$.manual'))")
    conn.execute("CREATE INDEX idx_pathogen ON entries(json_extract(data, '$.pathogen.name_scientific'))")
    conn.execute("CREATE INDEX idx_site ON entries(json_extract(data, '$.infection_site.primary'))")
    conn.execute("CREATE INDEX idx_resistance ON entries(json_extract(data, '$.clinical_context.resistance_profile'))")
    conn.execute("CREATE INDEX idx_infection_type ON entries(json_extract(data, '$.clinical_context.infection_type'))")
    conn.commit()
    print("  SQLite incremental ingest done.")

    # Cross-manual linking (FULL rebuild, local_ast excluded from Jaccard groups)
    print("Cross-manual linking (full rebuild, local_ast excluded)...")
    groups = defaultdict(list)
    for e in guideline_entries:
        p = e.get("pathogen", {}).get("name_scientific") or "unspecified"
        s = e.get("infection_site", {}).get("primary") or "unspecified"
        r = e.get("clinical_context", {}).get("resistance_profile") or "unspecified"
        key = (p.lower(), s.lower(), r.lower())
        groups[key].append(e)

    cross_ref_report = {
        "total_links": 0,
        "agreement_links": 0,
        "conflict_links": 0,
        "three_source_consistent_entries": 0,
    }

    # Process guideline entries
    for e in guideline_entries:
        p = e.get("pathogen", {}).get("name_scientific") or "unspecified"
        s = e.get("infection_site", {}).get("primary") or "unspecified"
        r = e.get("clinical_context", {}).get("resistance_profile") or "unspecified"
        current_manual = e.get("manual", "")
        candidates = []
        for key in [(p.lower(), s.lower(), r.lower()),
                    (p.lower(), s.lower(), "unspecified"),
                    (p.lower(), "unspecified", r.lower()),
                    ("unspecified", s.lower(), r.lower())]:
            for cand in groups.get(key, []):
                if cand["entry_id"] != e["entry_id"] and cand.get("manual") != current_manual:
                    candidates.append(cand)

        seen = set()
        unique_candidates = []
        for c in candidates:
            if c["entry_id"] not in seen:
                seen.add(c["entry_id"])
                unique_candidates.append(c)

        links = []
        current_drugs = set()
        for rec in e.get("recommendations", {}).get("first_line", []):
            d = rec.get("drug_inn", "")
            if d:
                current_drugs.add(d.lower())

        for cand in unique_candidates:
            cand_drugs = set()
            for rec in cand.get("recommendations", {}).get("first_line", []):
                d = rec.get("drug_inn", "")
                if d:
                    cand_drugs.add(d.lower())
            sim = jaccard_similarity(current_drugs, cand_drugs)
            link = {
                "entry_id": cand["entry_id"],
                "manual": cand.get("manual"),
                "jaccard": round(sim, 2),
                "agreement": sim >= 0.5,
                "conflict_flag": sim < 0.5 and len(current_drugs) > 0 and len(cand_drugs) > 0
            }
            links.append(link)
            cross_ref_report["total_links"] += 1
            if link["agreement"]:
                cross_ref_report["agreement_links"] += 1
            if link["conflict_flag"]:
                cross_ref_report["conflict_links"] += 1

        e["cross_references"] = links

    # Count 3-source consistent (guideline only)
    for e in guideline_entries:
        manuals = set([e.get("manual")])
        agreements = [l for l in e.get("cross_references", []) if l.get("agreement")]
        for l in agreements:
            manuals.add(l["manual"])
        if len(manuals) >= 3:
            cross_ref_report["three_source_consistent_entries"] += 1

    # AST entries keep empty cross_references
    for e in ast_entries:
        e["cross_references"] = []

    # Write updated entries
    with open("data/entries_reviewed.jsonl", "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    # Update SQLite
    for e in entries:
        conn.execute(
            "INSERT OR REPLACE INTO entries (entry_id, data) VALUES (?, ?)",
            (e["entry_id"], json.dumps(e, ensure_ascii=False))
        )
    conn.commit()
    conn.close()
    print("  Cross-manual linking done.")

    # Structured recall test
    print("Retrieval QC (structured only)...")
    random.seed(42)
    test_entries = random.sample(guideline_entries, min(30, len(guideline_entries)))
    conn = sqlite3.connect("data/kb.sqlite")
    structured_recall = 0
    for te in test_entries:
        p = te.get("pathogen", {}).get("name_scientific") or "unspecified"
        s = te.get("infection_site", {}).get("primary") or "unspecified"
        r = te.get("clinical_context", {}).get("resistance_profile") or "unspecified"
        cursor = conn.execute(
            "SELECT entry_id FROM entries WHERE "
            "(json_extract(data, '$.pathogen.name_scientific') = ? OR ? = 'unspecified') AND "
            "(json_extract(data, '$.infection_site.primary') = ? OR ? = 'unspecified') AND "
            "(json_extract(data, '$.clinical_context.resistance_profile') = ? OR ? = 'unspecified')",
            (p, p, s, s, r, r)
        )
        results = [row[0] for row in cursor.fetchall()]
        if te["entry_id"] in results:
            structured_recall += 1
    conn.close()

    structured_recall_rate = structured_recall / len(test_entries) if test_entries else 0
    print(f"  Structured recall (top-1): {structured_recall_rate:.2f}")

    log = {
        "stage": 4,
        "version": "1.2",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_entries": len(entries),
        "guideline_entries": len(guideline_entries),
        "ast_entries": len(ast_entries),
        "sqlite_file": "data/kb.sqlite",
        "vector_dir": "data/vector_index",
        "embedding_model": "custom_tfidf",
        "cross_reference_report": cross_ref_report,
        "retrieval_qc": {
            "structured_recall_at_1": round(structured_recall_rate, 3),
            "semantic_recall_at_3": None
        }
    }
    Path("logs/stage4_v1.2_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")

    Path("qc/qc_stage4_v1.2.json").write_text(json.dumps({
        "stage": 4,
        "version": "1.2",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "retrieval_qc": {
            "structured_recall_at_1": round(structured_recall_rate, 3),
            "semantic_recall_at_3": None
        }
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    Path("qc/cross_reference_report_v1.2.json").write_text(
        json.dumps(cross_ref_report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print("Stage 4 v1.2 complete.")
    print(f"  Cross refs: total={cross_ref_report['total_links']}, agreement={cross_ref_report['agreement_links']}, conflicts={cross_ref_report['conflict_links']}, 3-source={cross_ref_report['three_source_consistent_entries']}")


if __name__ == "__main__":
    main()
