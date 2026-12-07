from __future__ import annotations
import json, re
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from .models.schemas import EvidenceItem

PERIOD = "October 2026"
HEADER = re.compile(r"^(Motilal Oswal|Nippon India|Quant|Bandhan|SBI|Parag Parikh \(PPFAS\)|ICICI Prudential|HDFC|Mirae Asset|Invesco|Kotak Mahindra)$", re.I)

def parse_pdf(pdf_path: str | Path) -> dict:
    """Parse one numbered holdings page per fund house; fail closed on malformed data."""
    import pymupdf as fitz
    doc = fitz.open(pdf_path)
    result = {"disclosure_period": PERIOD, "source_document": Path(pdf_path).name, "fund_houses": {}}
    for page_no, page in enumerate(doc, 1):
        lines = [re.sub(r"\s+", " ", s).strip() for s in page.get_text().splitlines() if s.strip()]
        found = None
        start = 0
        for i, line in enumerate(lines):
            m = HEADER.fullmatch(line)
            if m:
                found, start = m.group(1), i + 1
                break
        if not found:
            continue
        holdings = []
        for line in lines[start:]:
            if line.lower().startswith("source:"):
                break
            m = re.match(r"^(\d{1,2})\.\s*(.+)$", line)
            if m:
                holdings.append({"rank": int(m.group(1)), "stock_name": m.group(2).strip()})
        if found in result["fund_houses"]:
            raise ValueError(f"Duplicate fund house: {found}")
        if len(holdings) != 25 or [x["rank"] for x in holdings] != list(range(1, 26)):
            raise ValueError(f"{found}: expected 25 numbered holdings; parsed {len(holdings)} on page {page_no}")
        result["fund_houses"][found] = {"page": page_no, "holdings": holdings}
    if len(result["fund_houses"]) != 11:
        raise ValueError(f"Expected 11 fund houses from source PDF, found {len(result['fund_houses'])}")
    return result

def build(pdf_path: str | Path, output_path: str | Path) -> dict:
    data = parse_pdf(pdf_path)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data

def ingest_uploaded_pdf(source_name: str, content: bytes, chunk_size: int = 1100) -> tuple[str, list[EvidenceItem], bool]:
    """Extract searchable page chunks and tables while deduplicating by content hash.

    The digest is content based so renaming the same report cannot multiply evidence.
    """
    import pymupdf as fitz
    digest = hashlib.sha256(content).hexdigest()
    doc = fitz.open(stream=content, filetype="pdf")
    uploaded_at = datetime.now(timezone.utc).isoformat()
    evidence: list[EvidenceItem] = []
    for page_number, page in enumerate(doc, 1):
        text = page.get_text("text").strip()
        tables: list[str] = []
        try:
            for table in page.find_tables().tables:
                tables.append("\n".join(" | ".join(str(cell or "") for cell in row) for row in table.extract()))
        except Exception:
            # Table detection differs by PDF; page text remains a useful fallback.
            pass
        full_text = "\n".join(part for part in [text, *tables] if part)
        for offset in range(0, len(full_text), chunk_size):
            chunk = full_text[offset:offset + chunk_size].strip()
            if chunk:
                evidence.append(EvidenceItem(chunk, "uploaded_pdf", source_name, {"doc_hash": digest, "page": page_number, "uploaded_at": uploaded_at}))
    doc.close()
    return digest, evidence, bool(evidence)

if __name__ == "__main__":
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    parsed = build(root / "data" / "holdings.pdf", root / "data" / "holdings.json")
    print(f"Parsed {len(parsed['fund_houses'])} fund houses / {sum(len(x['holdings']) for x in parsed['fund_houses'].values())} holdings")
