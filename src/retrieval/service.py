"""One retrieval surface for base holdings and session PDF evidence."""
from pathlib import Path
import hashlib
from typing import Any
from src.models.schemas import EvidenceItem
from src.portfolio import Portfolio
from src.ingestion import ingest_uploaded_pdf
from src.stock_data import SYMBOLS


class RetrievalService:
    """Combine deterministic portfolio facts with semantic document search."""
    def __init__(self, portfolio: Portfolio, db_dir: str | Path = "chroma_db") -> None:
        self.portfolio = portfolio
        self.uploads: dict[str, list[EvidenceItem]] = {}
        self.upload_names: dict[str, str] = {}
        self.upload_errors: dict[str, str] = {}
        self.mode = "lexical"
        self.error: str | None = None
        try:
            import chromadb
            from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
            self.client = chromadb.PersistentClient(path=str(db_dir))
            ef = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
            self.collection = self.client.get_or_create_collection("fundlens_evidence", embedding_function=ef)
            self.mode = "chroma + sentence-transformers"
            ids, docs, metas = [], [], []
            for fund, record in portfolio.data["fund_houses"].items():
                doc = f"{fund} holdings ({portfolio.data['disclosure_period']}): " + ", ".join(x["stock_name"] for x in record["holdings"])
                ids.append("base-" + hashlib.sha256(fund.encode()).hexdigest())
                docs.append(doc)
                metas.append({"source_name": portfolio.data["source_document"], "source_type": "portfolio", "fund_house": fund, "page": record["page"]})
            self.collection.upsert(ids=ids, documents=docs, metadatas=metas)
        except Exception as exc:
            self.collection = None
            self.error = f"{type(exc).__name__}: {exc}"

    def add_pdf(self, name: str, content: bytes) -> tuple[str, bool]:
        """Extract, deduplicate, and index a PDF without replacing base data."""
        try:
            doc_hash, evidence, is_new = ingest_uploaded_pdf(name, content)
        except Exception as exc:
            import hashlib
            doc_hash = hashlib.sha256(content).hexdigest()
            self.upload_names[doc_hash] = name
            self.uploads.setdefault(doc_hash, [])
            self.upload_errors[doc_hash] = f"{type(exc).__name__}: {exc}"
            return doc_hash, False
        self.upload_names[doc_hash] = name
        if not evidence:
            self.upload_errors[doc_hash] = "No extractable text or tables were found in this PDF."
        if not is_new or doc_hash in self.uploads:
            return doc_hash, False
        self.uploads[doc_hash] = evidence
        if self.collection:
            self.collection.upsert(ids=[f"{doc_hash}-{i}" for i in range(len(evidence))], documents=[e.content for e in evidence], metadatas=[{"source_name": e.source_name, "source_type": "uploaded_pdf", "doc_hash": doc_hash, **e.metadata} for e in evidence])
        return doc_hash, True

    @property
    def active_documents(self) -> list[str]:
        """Names of PDFs currently retained in this session's retrieval store."""
        if getattr(self, "upload_names", None):
            return list(dict.fromkeys(self.upload_names.values()))
        return list(dict.fromkeys(item.source_name for items in self.uploads.values() for item in items))

    def company_candidates(self, query: str = "", limit: int = 20) -> list[dict[str, Any]]:
        """Return bounded known-company candidates and the local sources naming each."""
        from src.portfolio import norm

        portfolio_names = list(dict.fromkeys(h["stock_name"] for fund in self.portfolio.houses for h in self.portfolio.data["fund_houses"][fund]["holdings"]))
        docs = [item for items in self.uploads.values() for item in items]
        doc_text = " ".join(item.content.lower() for item in docs)
        normalized_text = norm(doc_text)
        candidates: list[dict[str, Any]] = []
        for name in portfolio_names:
            sources = ["Portfolio holdings"]
            normalized_name = norm(name)
            if normalized_name and normalized_name in normalized_text:
                sources.extend(dict.fromkeys(item.source_name for item in docs if normalized_name in norm(item.content)))
            candidates.append({"name": name, "sources": sources})
        padded_text = f" {normalized_text} "
        for alias in sorted(SYMBOLS, key=len, reverse=True):
            if f" {alias} " not in padded_text:
                continue
            ticker = SYMBOLS[alias]
            alias_sources = list(dict.fromkeys(item.source_name for item in docs if f" {alias} " in f" {norm(item.content)} "))
            matched = next((candidate for candidate in candidates if candidate["name"].lower().startswith(alias)), None)
            if matched:
                matched["sources"].extend(doc_name for doc_name in alias_sources if doc_name not in matched["sources"])
                continue
            name = alias.title()
            sources = alias_sources
            if not sources:
                continue
            candidates.append({"name": name, "ticker": ticker, "sources": sources})
        # Prioritize names explicitly present in an uploaded document, then stable portfolio order.
        candidates.sort(key=lambda c: (not any(s != "Portfolio holdings" for s in c["sources"]), c["name"].lower()))
        seen, result = set(), []
        for candidate in candidates:
            key = candidate["name"].casefold()
            if key not in seen:
                result.append(candidate)
                seen.add(key)
            if len(result) >= limit:
                break
        return result

    def search(self, query: str, k: int = 6) -> list[EvidenceItem]:
        """Search structured portfolio records and uploaded PDFs together."""
        results: list[EvidenceItem] = []
        plan = query.lower()
        base_items: list[EvidenceItem] = []
        for fund, record in self.portfolio.data["fund_houses"].items():
            base_items.append(EvidenceItem(f"{fund} holdings: " + ", ".join(x["stock_name"] for x in record["holdings"]), "portfolio", self.portfolio.data["source_document"], {"fund_house": fund, "page": record["page"]}))
        funds = self.portfolio.resolve_funds(query)
        stocks = [self.portfolio.stock_name(query)]
        for fund in funds:
            rec = self.portfolio.data["fund_houses"][fund]
            results.append(EvidenceItem(f"{fund} holdings ({self.portfolio.data['disclosure_period']}): " + ", ".join(self.portfolio.by_fund(fund)), "portfolio", self.portfolio.data["source_document"], {"fund_house": fund, "page": rec["page"]}))
        for stock in stocks:
            if stock:
                holders = self.portfolio.funds_holding(stock)
                results.append(EvidenceItem(f"{stock} is held by: {', '.join(holders) or 'no disclosed fund houses'}", "portfolio", self.portfolio.data["source_document"]))
        upload_items = [item for items in self.uploads.values() for item in items]
        references_pdf = any(term in plan for term in ("pdf", "document", "uploaded", "upload"))
        if references_pdf and upload_items:
            # Pronouns such as "the PDF" have no semantic terms; active uploaded chunks
            # must still be available to the Context Builder for these requests.
            results.extend(upload_items[:max(k, 12)])
        elif references_pdf and self.active_documents:
            for digest, name in getattr(self, "upload_names", {}).items():
                error = getattr(self, "upload_errors", {}).get(digest, "No matching extracted text is available.")
                results.append(EvidenceItem(f"Active uploaded PDF: {name}. No matching searchable chunks were retrieved. Extraction/retrieval status: {error}", "uploaded_pdf_status", name, {"doc_hash": digest, "status": "no_searchable_content"}))
        elif self.collection and self.collection.count():
            try:
                raw = self.collection.query(query_texts=[query], n_results=min(k, self.collection.count()))
                docs = raw.get("documents", [[]])[0]
                metas = raw.get("metadatas", [[]])[0]
                for doc, meta in zip(docs, metas):
                    item = EvidenceItem(doc, meta.get("source_type", "uploaded_pdf"), meta.get("source_name", "uploaded PDF"), meta)
                    if not any(existing.content == item.content for existing in results):
                        results.append(item)
            except Exception:
                results.extend(self._lexical(plan, base_items + upload_items, k))
        else:
            results.extend(self._lexical(plan, base_items + upload_items, k))
        return results if references_pdf and upload_items else results[:k]

    @staticmethod
    def _lexical(query: str, items: list[EvidenceItem], k: int) -> list[EvidenceItem]:
        """Rank PDF chunks by token overlap when embeddings are unavailable."""
        tokens = set(query.split())
        return sorted(items, key=lambda e: len(tokens & set(e.content.lower().split())), reverse=True)[:k]
