"""
ingest.py - turn data/handbook.pdf into data/chunks.json (the RAG knowledge base).

Run:  python ingest.py            (needs poppler's `pdftotext`, or `pip install pypdf`)
The prebuilt data/chunks.json already ships with the project, so you only need
this if you replace the handbook PDF.
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).parent
PDF = ROOT / "data" / "handbook.pdf"
OUT = ROOT / "data" / "chunks.json"

# Section starts (printed page numbers) taken from the handbook's Table of Contents.
SECTIONS = [
    (1, "The University"), (3, "University Anthem"), (4, "Graduate Attributes"),
    (9, "Campuses"), (12, "Library Services"), (17, "Academic Calendar 2026-27"),
    (28, "Academic Programmes"), (45, "National Education Policy Guidelines"),
    (50, "Assessment and Promotion Policy"), (76, "Fee Concession and Scholarships"),
    (79, "International Students"), (80, "Student Development"), (81, "Student Council"),
    (83, "Policy on Students with Special Needs"), (84, "Regulations"), (101, "Centres"),
]
TARGET, OVERLAP = 600, 100  # characters


def extract_pages():
    try:
        raw = subprocess.run(["pdftotext", "-layout", str(PDF), "-"],
                             capture_output=True, text=True, check=True).stdout
        return raw.split("\f")
    except Exception:
        from pypdf import PdfReader  # fallback
        return [p.extract_text() or "" for p in PdfReader(str(PDF)).pages]


def printed_page(text):
    m = re.search(r"Handbook 2026-27\s+(\d+)\s*$", text.strip(), re.M) or \
        re.search(r"^\s*(\d+)\s+CHRIST \(Deemed", text, re.M)
    return int(m.group(1)) if m else None


def clean(text):
    lines = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or re.fullmatch(r"Handbook 2026-27\s+\d+", ln) or re.fullmatch(r"\d+\s+CHRIST \(Deemed to be University\)", ln):
            lines.append("")
            continue
        lines.append(re.sub(r"\s{3,}", " | ", ln))   # keep table cells apart
    out = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def section_for(p):
    name = SECTIONS[0][1]
    for start, title in SECTIONS:
        if p is not None and p >= start:
            name = title
    return name


def chunk_page(text):
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], ""
    for para in paras:
        if cur and len(cur) + len(para) > TARGET:
            chunks.append(cur)
            cur = cur[-OVERLAP:] + "\n" + para if len(cur) > OVERLAP else para
        else:
            cur = (cur + "\n\n" + para) if cur else para
    if cur:
        chunks.append(cur)
    return chunks


def main():
    pages = extract_pages()
    out, last = [], 0
    for idx, raw in enumerate(pages, start=1):
        text = clean(raw)
        if len(text) < 40:
            continue
        pp = printed_page(raw)
        if pp is None:
            pp = last + 1 if last else None
        else:
            last = pp
        for c in chunk_page(text):
            out.append({"id": len(out), "page": pp, "pdf_page": idx,
                        "section": section_for(pp), "text": c})
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} chunks from {len(pages)} PDF pages -> {OUT}")


if __name__ == "__main__":
    sys.exit(main())
