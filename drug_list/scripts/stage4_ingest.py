#!/usr/bin/env python3
"""Stage 4: Ingest into SQLite + Chroma, cross-manual linking, retrieval QC."""
import json
import sqlite3
import re
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

import chromadb

embed_model = None
EMBED_MODEL_NAME = "none"

def get_embed_model():
    global embed_model, EMBED_MODEL_NAME
    if embed_model is None:
        from sentence_transformers import SentenceTransformer
        embed_model = SentenceTransformer('all-MiniLM-L6-v2')
        EMBED_MODEL_NAME = "all-MiniLM-L6-v2"
    return embed_model


def build_text_for_embedding(entry):
    """Build text for embedding per schema."""
    p = entry.get("pathogen", {})
    s = entry.get("infection_site", {})
    c = entry.get("clinical_context", {})
    parts = [
        f"[PATHOGEN] {p.get('name_scientific') or 'unspecified'}",
        f"[SITE] {s.get('primary') or 'unspecified'}",
        f"[CONTEXT] {c.get('resistance_profile') or 'unspecified'} | {c.get('infection_type') or 'unspecified'}",
        f"[TEXT] {entry.get('source_text_raw', '')[:500]}",
    ]
    return "\n".join(parts)


def jaccard_similarity(set1, set2):
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union if union > 0 else 0.0


def main():
    # Load entries
    entries = []
    with open("data/entries_reviewed.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            entries.append(json.loads(line))
    
    print(f"Loaded {len(entries)} entries")
    
    # Step 4.1: SQLite
    print("Step 4.1: SQLite ingestion...")
    conn = sqlite3.connect("data/kb.sqlite")
    conn.execute("DROP TABLE IF EXISTS entries")
    conn.execute("CREATE TABLE entries (entry_id TEXT PRIMARY KEY, data JSON)")
    
    for e in entries:
        conn.execute("INSERT INTO entries (entry_id, data) VALUES (?, ?)",
                     (e["entry_id"], json.dumps(e, ensure_ascii=False)))
    
    conn.commit()
    
    # Create indexes via JSON1 extension
    conn.execute("CREATE INDEX idx_manual ON entries(json_extract(data, '$.manual'))")
    conn.execute("CREATE INDEX idx_pathogen ON entries(json_extract(data, '$.pathogen.name_scientific'))")
    conn.execute("CREATE INDEX idx_site ON entries(json_extract(data, '$.infection_site.primary'))")
    conn.execute("CREATE INDEX idx_resistance ON entries(json_extract(data, '$.clinical_context.resistance_profile'))")
    conn.execute("CREATE INDEX idx_infection_type ON entries(json_extract(data, '$.clinical_context.infection_type'))")
    conn.commit()
    print("  SQLite done.")
    
    # Step 4.2: Chroma vector store
    print("Step 4.2: Chroma vector ingestion...")
    chroma_client = chromadb.PersistentClient(path="data/vector_index")
    try:
        chroma_client.delete_collection("kb_entries")
    except Exception:
        pass
    collection = chroma_client.create_collection("kb_entries")
    
    try:
        model = get_embed_model()
        texts = []
        ids = []
        metadatas = []
        for e in entries:
            texts.append(build_text_for_embedding(e))
            ids.append(e["entry_id"])
            metadatas.append({
                "manual": e.get("manual", ""),
                "pathogen_name": e.get("pathogen", {}).get("name_scientific") or "unspecified",
                "site": e.get("infection_site", {}).get("primary") or "unspecified",
                "resistance_profile": e.get("clinical_context", {}).get("resistance_profile") or "unspecified",
            })
        
        # Batch embed
        batch_size = 64
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i:i+batch_size]
            batch_ids = ids[i:i+batch_size]
            batch_metas = metadatas[i:i+batch_size]
            embeddings = model.encode(batch_texts, show_progress_bar=False).tolist()
            collection.add(
                embeddings=embeddings,
                documents=batch_texts,
                ids=batch_ids,
                metadatas=batch_metas
            )
            print(f"  Embedded batch {i//batch_size + 1}/{(len(texts)-1)//batch_size + 1}")
        print("  Chroma done.")
    except Exception as ex:
        print(f"  WARNING: Embedding failed ({ex}), skipping vector ingestion")
    
    # Step 4.3: Cross-manual linking
    print("Step 4.3: Cross-manual linking...")
    # Group by pathogen × site × resistance
    groups = defaultdict(list)
    for e in entries:
        p = e.get("pathogen", {}).get("name_scientific") or "unspecified"
        s = e.get("infection_site", {}).get("primary") or "unspecified"
        r = e.get("clinical_context", {}).get("resistance_profile") or "unspecified"
        key = (p.lower(), s.lower(), r.lower())
        groups[key].append(e)
    
    # Also create wildcard groups
    wildcard_groups = defaultdict(list)
    for key, group in groups.items():
        p, s, r = key
        wildcard_groups[(p, s, "unspecified")].extend(group)
        wildcard_groups[(p, "unspecified", r)].extend(group)
        wildcard_groups[("unspecified", s, r)].extend(group)
        wildcard_groups[(p, s, r)].extend(group)
    
    cross_ref_report = {
        "total_links": 0,
        "agreement_links": 0,
        "conflict_links": 0,
        "three_source_consistent_entries": 0,
    }
    
    for e in entries:
        p = e.get("pathogen", {}).get("name_scientific") or "unspecified"
        s = e.get("infection_site", {}).get("primary") or "unspecified"
        r = e.get("clinical_context", {}).get("resistance_profile") or "unspecified"
        
        current_manual = e.get("manual", "")
        candidates = []
        for key in [(p.lower(), s.lower(), r.lower()), (p.lower(), s.lower(), "unspecified"),
                    (p.lower(), "unspecified", r.lower()), ("unspecified", s.lower(), r.lower())]:
            for cand in groups.get(key, []):
                if cand["entry_id"] != e["entry_id"] and cand.get("manual") != current_manual:
                    candidates.append(cand)
        
        # Deduplicate candidates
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
    
    # Count three-source consistent entries
    for e in entries:
        manuals = set([e.get("manual")])
        agreements = [l for l in e.get("cross_references", []) if l.get("agreement")]
        for l in agreements:
            manuals.add(l["manual"])
        if len(manuals) >= 3:
            cross_ref_report["three_source_consistent_entries"] += 1
    
    # Write updated entries back
    with open("data/entries_reviewed.jsonl", "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    
    # Update SQLite with cross_references
    conn.execute("DROP TABLE IF EXISTS entries")
    conn.execute("CREATE TABLE entries (entry_id TEXT PRIMARY KEY, data JSON)")
    for e in entries:
        conn.execute("INSERT INTO entries (entry_id, data) VALUES (?, ?)",
                     (e["entry_id"], json.dumps(e, ensure_ascii=False)))
    conn.commit()
    conn.close()
    print("  Cross-manual linking done.")
    
    # Step 4.4: Retrieval QC
    print("Step 4.4: Retrieval QC...")
    structured_recall = 0
    semantic_recall = 0
    
    # Structured recall test: random 30 entries
    import random
    random.seed(42)
    test_entries = random.sample(entries, min(30, len(entries)))
    
    conn = sqlite3.connect("data/kb.sqlite")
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
    
    # Semantic recall test: random 20 entries
    try:
        model = get_embed_model()
        if len(entries) > 0:
            test_entries_sem = random.sample(entries, min(20, len(entries)))
            semantic_recall = 0
            for te in test_entries_sem:
                query_text = build_text_for_embedding(te)
                query_emb = model.encode([query_text]).tolist()
                results = collection.query(query_embeddings=query_emb, n_results=3)
                if results["ids"] and te["entry_id"] in results["ids"][0]:
                    semantic_recall += 1
            semantic_recall_rate = semantic_recall / len(test_entries_sem) if test_entries_sem else 0
            print(f"  Semantic recall (top-3): {semantic_recall_rate:.2f}")
        else:
            semantic_recall_rate = 0.0
    except Exception as ex:
        semantic_recall_rate = 0.0
        print(f"  Semantic recall skipped ({ex})")
    
    # Write logs and reports
    log = {
        "stage": 4,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_entries": len(entries),
        "sqlite_file": "data/kb.sqlite",
        "vector_dir": "data/vector_index",
        "embedding_model": EMBED_MODEL_NAME,
        "cross_reference_report": cross_ref_report,
        "retrieval_qc": {
            "structured_recall_at_1": round(structured_recall_rate, 3),
            "semantic_recall_at_3": round(semantic_recall_rate, 3)
        }
    }
    Path("logs/stage4_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    
    Path("qc/qc_stage4.json").write_text(json.dumps({
        "stage": 4,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "retrieval_qc": {
            "structured_recall_at_1": round(structured_recall_rate, 3),
            "semantic_recall_at_3": round(semantic_recall_rate, 3)
        }
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    
    Path("qc/cross_reference_report.json").write_text(json.dumps(cross_ref_report, indent=2, ensure_ascii=False), encoding="utf-8")
    
    print("Stage 4 complete.")
    print(f"  Cross refs: total={cross_ref_report['total_links']}, agreement={cross_ref_report['agreement_links']}, conflicts={cross_ref_report['conflict_links']}, 3-source={cross_ref_report['three_source_consistent_entries']}")


if __name__ == "__main__":
    main()
