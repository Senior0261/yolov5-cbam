#!/usr/bin/env python3
"""Stage 4 Part 2: Lightweight vector index using TF-IDF (no heavy ML deps)."""
import json
import math
import re
from pathlib import Path
from collections import Counter, defaultdict
import pickle


def tokenize(text):
    """Simple lowercase word tokenizer."""
    return re.findall(r'[a-z]+', text.lower())


def compute_tfidf_vectors(docs):
    """Compute TF-IDF vectors for a list of documents (strings)."""
    tokenized = [tokenize(d) for d in docs]
    
    # Document frequency
    df = Counter()
    for tokens in tokenized:
        for tok in set(tokens):
            df[tok] += 1
    n_docs = len(docs)
    idf = {tok: math.log((n_docs + 1) / (freq + 1)) + 1 for tok, freq in df.items()}
    
    vectors = []
    for tokens in tokenized:
        tf = Counter(tokens)
        vec = {}
        for tok, count in tf.items():
            if tok in idf:
                vec[tok] = count * idf[tok]
        # L2 normalize
        norm = math.sqrt(sum(v**2 for v in vec.values()))
        if norm > 0:
            vec = {k: v / norm for k, v in vec.items()}
        vectors.append(vec)
    
    return vectors, idf


def cosine_similarity(vec1, vec2):
    """Compute cosine similarity between two sparse vectors."""
    common = set(vec1.keys()) & set(vec2.keys())
    dot = sum(vec1[k] * vec2[k] for k in common)
    return dot


def main():
    entries = []
    with open("data/entries_reviewed.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            entries.append(json.loads(line))
    
    print(f"Loaded {len(entries)} entries")
    
    # Build vector texts
    docs = []
    for e in entries:
        parts = []
        pathogen = e.get("pathogen", {})
        if pathogen.get("name_scientific"):
            parts.append(f"[PATHOGEN] {pathogen['name_scientific']}")
        if pathogen.get("gram_stain"):
            parts.append(f"[GRAM] {pathogen['gram_stain']}")
        if pathogen.get("morphology"):
            parts.append(f"[MORPH] {pathogen['morphology']}")
        
        site = e.get("infection_site", {})
        if site.get("primary"):
            parts.append(f"[SITE] {site['primary']}")
        if site.get("anatomical_region"):
            parts.append(f"[REGION] {site['anatomical_region']}")
        
        ctx = e.get("clinical_context", {})
        if ctx.get("infection_type"):
            parts.append(f"[TYPE] {ctx['infection_type']}")
        if ctx.get("resistance_profile"):
            parts.append(f"[RESIST] {ctx['resistance_profile']}")
        if ctx.get("severity"):
            parts.append(f"[SEVERITY] {ctx['severity']}")
        
        for rec in e.get("recommendations", {}).get("first_line", []):
            if rec.get("drug_inn"):
                parts.append(f"[DRUG] {rec['drug_inn']}")
            if rec.get("drug_class"):
                parts.append(f"[CLASS] {rec['drug_class']}")
        
        raw = e.get("source_text_raw", "")
        if raw:
            parts.append(f"[TEXT] {raw}")
        
        docs.append(" ".join(parts))
    
    print("Computing TF-IDF vectors...")
    vectors, idf = compute_tfidf_vectors(docs)
    print(f"  Vocabulary size: {len(idf)}")
    
    # Save vector index
    Path("data/vector_index").mkdir(parents=True, exist_ok=True)
    index_data = {
        "entries": [{"entry_id": e["entry_id"], "vector": v, "text": d}
                    for e, v, d in zip(entries, vectors, docs)],
        "idf": idf
    }
    with open("data/vector_index/tfidf_index.pkl", "wb") as f:
        pickle.dump(index_data, f)
    print("  Saved TF-IDF index.")
    
    # Semantic retrieval QC
    print("Semantic retrieval QC...")
    import random
    random.seed(42)
    test_entries = random.sample(entries, min(30, len(entries)))
    
    semantic_recall_at_3 = 0
    for i, te in enumerate(test_entries):
        test_vec = vectors[entries.index(te)]
        # Compute similarity with all other entries
        sims = []
        for j, other_vec in enumerate(vectors):
            if j == entries.index(te):
                continue
            sim = cosine_similarity(test_vec, other_vec)
            sims.append((sim, entries[j]["entry_id"]))
        
        sims.sort(key=lambda x: x[0], reverse=True)
        top3 = [entry_id for _, entry_id in sims[:3]]
        if te["entry_id"] in top3:
            semantic_recall_at_3 += 1
    
    recall_rate = semantic_recall_at_3 / len(test_entries) if test_entries else 0
    print(f"  Semantic recall@3: {recall_rate:.2f}")
    
    # Update log
    log = json.loads(Path("logs/stage4_log.json").read_text(encoding="utf-8"))
    log["retrieval_qc"]["semantic_recall_at_3"] = round(recall_rate, 3)
    log["embedding_model"] = "custom_tfidf"
    log["vector_method"] = "tfidf_cosine"
    Path("logs/stage4_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    
    # Update QC
    qc = json.loads(Path("qc/qc_stage4.json").read_text(encoding="utf-8"))
    qc["retrieval_qc"]["semantic_recall_at_3"] = round(recall_rate, 3)
    Path("qc/qc_stage4.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
    
    print("Stage 4 (vector part) complete.")


if __name__ == "__main__":
    main()
