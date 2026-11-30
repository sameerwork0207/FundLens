from __future__ import annotations
import json, re
from pathlib import Path
import pymupdf as fitz

PERIOD = "October 2026"
HEADER = re.compile(r"^(Motilal Oswal|Nippon India|Quant|Bandhan|SBI|Parag Parikh \(PPFAS\)|ICICI Prudential|HDFC|Mirae Asset|Invesco|Kotak Mahindra)$", re.I)

def parse_pdf(pdf_path: str | Path) -> dict:
    """Parse one numbered holdings page per fund house; fail closed on malformed data."""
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

if __name__ == "__main__":
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    parsed = build(root / "data" / "holdings.pdf", root / "data" / "holdings.json")
    print(f"Parsed {len(parsed['fund_houses'])} fund houses / {sum(len(x['holdings']) for x in parsed['fund_houses'].values())} holdings")
