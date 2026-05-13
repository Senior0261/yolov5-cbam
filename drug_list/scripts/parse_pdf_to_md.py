#!/usr/bin/env python3
"""Parse PDF to Markdown with page anchors and table extraction."""
import fitz  # pymupdf
import json
import re
import sys
from pathlib import Path
from datetime import datetime


def is_bold(span):
    """Check if a text span is bold (by font name)."""
    font = span.get("font", "").lower()
    return "bold" in font or "heavy" in font or "black" in font or "demi" in font


def extract_tables(page):
    """Extract tables from a page and return list of (bbox, markdown)."""
    try:
        tables = page.find_tables()
        results = []
        for tab in tables.tables:
            df = tab.to_pandas()
            lines = []
            headers = [str(c) if c is not None else "" for c in df.columns]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("|" + "|".join(["---"] * len(headers)) + "|")
            for _, row in df.iterrows():
                cells = [str(v) if v is not None else "" for v in row.values]
                lines.append("| " + " | ".join(cells) + " |")
            md = "\n".join(lines)
            results.append((tab.bbox, md))
        return results
    except Exception as e:
        return []


def page_to_structured_text(page, page_num):
    """Convert a single page to structured markdown text."""
    tables = extract_tables(page)
    table_bboxes = [t[0] for t in tables]
    
    text_dict = page.get_text("dict")
    
    # Collect all blocks with their info
    blocks_info = []
    for block in text_dict["blocks"]:
        if "lines" not in block:
            continue
        block_bbox = block["bbox"]
        # Check if block is inside a table
        in_table = False
        for tb in table_bboxes:
            if (block_bbox[0] >= tb[0] - 2 and block_bbox[1] >= tb[1] - 2 and
                block_bbox[2] <= tb[2] + 2 and block_bbox[3] <= tb[3] + 2):
                in_table = True
                break
        if in_table:
            continue
        
        block_text = []
        sizes = []
        bolds = []
        for line in block["lines"]:
            line_text = []
            for span in line["spans"]:
                line_text.append(span["text"])
                sizes.append(span["size"])
                bolds.append(is_bold(span))
            block_text.append("".join(line_text))
        
        full_text = " ".join(block_text).strip()
        if not full_text:
            continue
        
        avg_size = sum(sizes) / len(sizes) if sizes else 10
        is_bold_block = any(bolds) if bolds else False
        
        blocks_info.append({
            "text": full_text,
            "size": avg_size,
            "bold": is_bold_block,
            "bbox": block_bbox
        })
    
    lines = [f"<!-- page: {page_num} -->"]
    
    for b in blocks_info:
        text = b["text"]
        size = b["size"]
        bold = b["bold"]
        
        # Heading heuristics
        if bold and size > 14 and len(text) < 100 and not text.endswith('.'):
            if size > 20:
                lines.append(f"# {text}")
            elif size > 16:
                lines.append(f"## {text}")
            else:
                lines.append(f"### {text}")
        elif bold and len(text) < 80 and not text.endswith('.'):
            lines.append(f"**{text}**")
        else:
            lines.append(text)
    
    # Insert tables
    for _, md in tables:
        lines.append("")
        lines.append(md)
        lines.append("")
    
    return "\n\n".join(lines), tables


def parse_pdf(pdf_path, manual_id, manual_year, sub_doc=None):
    """Parse a PDF and write raw markdown + chapter index."""
    pdf_path = Path(pdf_path)
    out_dir = Path("source")
    out_dir.mkdir(exist_ok=True)
    
    doc = fitz.open(pdf_path)
    md_lines = []
    chapters = []
    
    print(f"Parsing {pdf_path.name} ({len(doc)} pages)...")
    
    for i in range(len(doc)):
        page = doc.load_page(i)
        page_num = i + 1
        page_md, tables = page_to_structured_text(page, page_num)
        md_lines.append(page_md)
        
        # Detect headings for chapter index
        for line in page_md.split("\n"):
            if line.startswith("# "):
                chapters.append({
                    "chapter_id": f"{manual_id}-{re.sub(r'[^a-zA-Z0-9]', '_', line[2:].lower())[:50]}",
                    "title": line[2:].strip(),
                    "level": 1,
                    "page_start": page_num,
                    "page_end": page_num
                })
            elif line.startswith("## "):
                chapters.append({
                    "chapter_id": f"{manual_id}-{re.sub(r'[^a-zA-Z0-9]', '_', line[3:].lower())[:50]}",
                    "title": line[3:].strip(),
                    "level": 2,
                    "page_start": page_num,
                    "page_end": page_num
                })
            elif line.startswith("### "):
                chapters.append({
                    "chapter_id": f"{manual_id}-{re.sub(r'[^a-zA-Z0-9]', '_', line[4:].lower())[:50]}",
                    "title": line[4:].strip(),
                    "level": 3,
                    "page_start": page_num,
                    "page_end": page_num
                })
    
    page_count = len(doc)
    doc.close()
    
    # Merge adjacent chapters with same title
    merged_chapters = []
    for ch in chapters:
        if merged_chapters and merged_chapters[-1]["title"] == ch["title"]:
            merged_chapters[-1]["page_end"] = ch["page_end"]
        else:
            merged_chapters.append(ch)
    
    md_content = "\n\n".join(md_lines)
    
    # Write markdown
    md_file = out_dir / f"{manual_id}_raw.md"
    md_file.write_text(md_content, encoding="utf-8")
    print(f"  Wrote {md_file} ({len(md_content)} chars, {page_count} pages)")
    
    # Write chapter index
    index = {
        "manual_id": manual_id,
        "manual_year": manual_year,
        "sub_doc": sub_doc,
        "chapters": merged_chapters
    }
    index_file = out_dir / f"{manual_id}_chapter_index.json"
    index_file.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  Wrote {index_file} ({len(merged_chapters)} chapters)")
    
    return md_file, index_file, page_count, len(merged_chapters)


if __name__ == "__main__":
    results = []
    
    # WHO AWaRe
    r = parse_pdf("PDF/9789240062382-eng.pdf", "who_aware", 2022)
    results.append({"manual": "who_aware", "pages": r[2], "chapters": r[3], "md": str(r[0]), "index": str(r[1])})
    
    # Stanford ASP
    r = parse_pdf("PDF/SHC-ABX-Dosing-Guide.pdf", "stanford_asp", None)
    results.append({"manual": "stanford_asp", "pages": r[2], "chapters": r[3], "md": str(r[0]), "index": str(r[1])})
    
    # NICE NG250 (pneumonia)
    r = parse_pdf("PDF/pneumonia-diagnosis-and-management-pdf-66144010347205.pdf", "nice_lrti", 2025, sub_doc="ng250")
    results.append({"manual": "nice_lrti", "pages": r[2], "chapters": r[3], "md": str(r[0]), "index": str(r[1])})
    
    # Write stage1_log
    log = {
        "stage": 1,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "input_files": ["PDF/9789240062382-eng.pdf", "PDF/SHC-ABX-Dosing-Guide.pdf", "PDF/pneumonia-diagnosis-and-management-pdf-66144010347205.pdf"],
        "output_files": [r["md"] for r in results] + [r["index"] for r in results],
        "results": results,
        "exceptions": []
    }
    Path("logs/stage1_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Stage 1 complete. Log written to logs/stage1_log.json")
