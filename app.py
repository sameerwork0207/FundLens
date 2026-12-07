"""FundLens Streamlit entrypoint; orchestration only, domain logic lives in src/."""
from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from src.ingestion import build
from src.market_data.service import MarketDataService
from src.models.schemas import ExecutionTrace
from src.observability.store import TraceStore
from src.portfolio import Portfolio
from src.research import ResearchService
from src.retrieval.service import RetrievalService

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
st.set_page_config(page_title="FundLens AI", page_icon="📈", layout="wide")


@st.cache_resource
def load_base() -> tuple[Portfolio, TraceStore]:
    """Load base disclosures and shared persistent services once per app process."""
    data_path = ROOT / "data" / "holdings.json"
    if not data_path.exists():
        build(ROOT / "data" / "holdings.pdf", data_path)
    portfolio = Portfolio()
    return portfolio, TraceStore(ROOT / "data" / "fundlens_traces.sqlite3")


portfolio, trace_store = load_base()
if "retriever" not in st.session_state:
    st.session_state.retriever = RetrievalService(portfolio, ROOT / ".chroma")
if "market" not in st.session_state:
    st.session_state.market = MarketDataService()
if "messages" not in st.session_state:
    st.session_state.messages = []
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

retriever: RetrievalService = st.session_state.retriever
market: MarketDataService = st.session_state.market
st.title("📈 FundLens AI")
st.caption("Research across disclosed portfolios, uploaded PDFs, and Yahoo Finance market data.")

with st.sidebar:
    st.header("Research sources")
    st.success(f"{len(portfolio.houses)} fund houses · {sum(len(portfolio.by_fund(f)) for f in portfolio.houses)} holdings")
    st.write("Retrieval:", retriever.mode)
    st.write("Groq:", "Connected" if os.getenv("GROQ_API_KEY") else "Fallback mode (no API key)")
    files = st.file_uploader("Add research PDFs", type=["pdf"], accept_multiple_files=True)
    if files:
        for uploaded in files:
            digest, added = retriever.add_pdf(uploaded.name, uploaded.getvalue())
            upload_error = retriever.upload_errors.get(digest)
            if upload_error:
                st.warning(f"Active PDF: {uploaded.name} · {upload_error}")
            else:
                st.caption(f"{'Indexed' if added else 'Already active'}: {uploaded.name} · {digest[:12]}")
    st.caption(f"Active uploaded documents: {len(retriever.active_documents)}")
    if st.button("Rebuild base portfolio index"):
        build(ROOT / "data" / "holdings.pdf", ROOT / "data" / "holdings.json")
        st.cache_resource.clear()
        st.rerun()

chat_tab, monitor_tab = st.tabs(["Research", "Recent traces"])
with chat_tab:
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    query = st.chat_input("Ask about holdings, uploaded reports, or stock performance")
    if query:
        started = time.perf_counter()
        st.session_state.messages.append({"role": "user", "content": query})
        result = ResearchService(portfolio, retriever, market).answer(query)
        latency_ms = (time.perf_counter() - started) * 1000
        sources = [item.source_name for item in result.evidence]
        trace = ExecutionTrace(query=query, session_id=st.session_state.session_id,
            timestamp=datetime.now(timezone.utc).isoformat(), intent=result.plan, active_sources=sorted(set(sources)),
            retrieval=[{"source_type": e.source_type, "source_name": e.source_name, "metadata": e.metadata, "preview": e.content[:300]} for e in result.evidence],
            api_calls=result.api_calls, context_metadata={"evidence_count": len(result.evidence), "context_chars": sum(len(e.content) for e in result.evidence)},
            response=result.answer, generation_mode=result.generation_mode, token_usage=result.token_usage,
            latency_ms=latency_ms, errors=([result.generation_error] if result.generation_error else []) + [f"{call.get('company', call.get('ticker'))}: {call['error']}" for call in result.api_calls if call.get("error")])
        trace_store.save(trace)
        st.session_state.messages.append({"role": "assistant", "content": result.answer})
        st.rerun()
with monitor_tab:
    traces = trace_store.recent(30)
    st.caption(f"SQLite trace store · {len(traces)} recent queries")
    for trace in traces:
        with st.expander(f"{trace['timestamp']} · {trace['generation_mode']} · {trace['latency_ms']:.0f} ms · {trace['query'][:100]}"):
            st.write("Trace:", trace["trace_id"], "Session:", trace["session_id"])
            st.write("Intent and entities:", trace["intent"])
            st.write("Active sources:", trace["active_sources"])
            st.write("External calls:", trace.get("external_calls", trace["api_calls"]))
            if trace["errors"]:
                st.error("; ".join(trace["errors"]))
            st.markdown("**Response**")
            st.markdown(trace["response"])
