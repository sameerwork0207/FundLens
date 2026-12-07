"""Coverage for runtime documents, unified evidence, fallback, and trace storage."""
import pytest

from src.generation.generator import ResponseGenerator
from src.ingestion import ingest_uploaded_pdf
from src.models.schemas import EvidenceItem, ExecutionTrace
from src.observability.store import TraceStore
from src.portfolio import Portfolio
from src.retrieval.service import RetrievalService
from src.research import ResearchService
from src.market_data.service import MarketDataService
from src.models.schemas import MarketSnapshot


def make_pdf(text: str) -> bytes:
    try:
        import pymupdf as fitz
    except (ImportError, OSError) as exc:
        pytest.skip(f"PyMuPDF native runtime unavailable: {exc}")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    content = doc.tobytes()
    doc.close()
    return content


def test_pdf_ingestion_is_hashed_and_page_attributed():
    raw = make_pdf("Quarterly revenue increased 18 percent")
    digest, evidence, added = ingest_uploaded_pdf("report.pdf", raw)
    assert added and len(digest) == 64
    assert evidence[0].metadata["page"] == 1
    assert evidence[0].metadata["doc_hash"] == digest
    assert "18 percent" in evidence[0].content


def test_retrieval_merges_holdings_and_uploaded_context():
    service = RetrievalService.__new__(RetrievalService)
    service.portfolio = Portfolio()
    service.uploads = {"hash": [EvidenceItem("Infosys revenue outlook", "uploaded_pdf", "report.pdf", {"page": 1})]}
    service.collection = None
    evidence = service.search("Who holds Infosys and revenue outlook?")
    assert any(item.source_type == "portfolio" for item in evidence)
    assert any(item.source_name == "report.pdf" for item in evidence)


def test_pdf_reference_always_includes_active_upload_chunks():
    service = RetrievalService.__new__(RetrievalService)
    service.portfolio = Portfolio()
    service.uploads = {"hash": [EvidenceItem("Infosys had strong revenue growth in this report.", "uploaded_pdf", "Stock & Fund-House Research Upload Test Document.pdf", {"page": 1})]}
    service.upload_names = {"hash": "Stock & Fund-House Research Upload Test Document.pdf"}
    service.upload_errors = {}
    service.collection = None
    found = service.search("Which company had maximum return in the pdf last month?")
    assert any("Infosys had strong revenue growth" in item.content for item in found)
    candidates = service.company_candidates()
    infosys = next(item for item in candidates if item["name"] == "Infosys")
    assert "Stock & Fund-House Research Upload Test Document.pdf" in infosys["sources"]


def test_pdf_reference_reports_active_file_when_no_chunks_were_extracted():
    service = RetrievalService.__new__(RetrievalService)
    service.portfolio = Portfolio()
    service.uploads = {"hash": []}
    service.upload_names = {"hash": "empty-report.pdf"}
    service.upload_errors = {"hash": "No extractable text or tables were found in this PDF."}
    service.collection = None
    evidence = service.search("What does the PDF say about companies?")
    assert any(item.source_name == "empty-report.pdf" and "No matching searchable chunks" in item.content for item in evidence)


def test_generator_falls_back_without_api_key():
    generator = ResponseGenerator(api_key="", context_budget=100)
    answer = generator.generate("What is known?", [EvidenceItem("Known fact", "pdf", "report.pdf")])
    assert generator.mode == "fallback"
    assert "Known fact" in answer and "report.pdf" in answer


def test_trace_store_round_trip(tmp_path):
    store = TraceStore(tmp_path / "traces.sqlite3")
    trace = ExecutionTrace(query="Who holds Infosys?", timestamp="2026-01-01T00:00:00+00:00", response="SBI", generation_mode="fallback")
    store.save(trace)
    result = store.recent(1)[0]
    assert result["trace_id"] == trace.trace_id
    assert result["query"] == "Who holds Infosys?"
    assert result["response"] == "SBI"
